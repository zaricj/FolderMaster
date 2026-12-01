"""
copy_toolkit.py - fast, flexible, multithreaded file copier.

Two modes
---------
list   : copy the files/folders named in a list file.
         Supported list formats: plain text (one entry per line), CSV/TSV (any delimiter,
         pick a column by index or header name), JSON (list of strings or list of objects).
         Entries can be file names, relative paths, absolute paths, folders, or globs.
folder : copy files from a source folder, filtered by glob patterns (e.g. *.xml).

Destination layout
------------------
flat     : every file lands directly in the destination folder.
preserve : the folder structure (relative to the source folder) is recreated.

Conflict policy (destination file already exists)
-------------------------------------------------
update    : copy only if the size differs or the source is newer  (default; makes re-runs cheap)
overwrite : always copy
skip      : never touch existing files
rename    : keep both, the new copy becomes "name (1).ext"

CLI examples
------------
  python -m src.core.copy_toolkit list Profiles_to_copy.txt --src E:\\Exports --dest E:\\Out --ext .xml
  python -m src.core.copy_toolkit list profiles.csv --src E:\\Exports --dest E:\\Out --column ProfileName
  python -m src.core.copy_toolkit folder --src \\\\server\\share\\Export --dest C:\\Local --pattern *.xml --layout preserve
  python -m src.core.copy_toolkit folder --src E:\\Logs --dest E:\\AllLogs --pattern *.log --dry-run

Python examples
---------------
  from src.core.copy_toolkit import copy_from_list, copy_from_folder
  copy_from_list("list.txt", source_dir=r"E:\\Exports", dest_dir=r"E:\\Out", extension=".xml")
  copy_from_folder(r"\\\\server\\share", r"C:\\Local", patterns=["*.xml"], layout="preserve", workers=16)

GUI / embedding hooks (all optional, see CopyOptions)
-----------------------------------------------------
  log               : callable receiving each status line (default: print)
  progress_callback : callable(done, total) called from the coordinating thread
  cancel_event      : threading.Event; when set, pending copies are skipped as "cancelled"
  collect_records   : keep a per-file record (source, destination, size, status, message)

Why threads: copying is I/O bound and Python releases the GIL during file reads/writes, so a
thread pool keeps several copies in flight (especially effective for network shares and SSDs)
without the startup/pickling overhead of multiprocessing.

Thread-safety: worker threads only *return* results; every mutation of CopyResult happens in
the thread that called copy_from_list/copy_from_folder, so no locking is needed.
"""
from __future__ import annotations

import argparse
import csv
import fnmatch
import io
import json
import os
import shutil
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, NamedTuple, Sequence, Union

try:
    from tqdm import tqdm
except ImportError:  # tqdm is optional
    tqdm = None

PathLike = Union[str, os.PathLike]

LAYOUTS = ("flat", "preserve")
CONFLICT_POLICIES = ("update", "overwrite", "skip", "rename")
LIST_FORMATS = ("auto", "lines", "csv", "json")
DEFAULT_WORKERS = min(32, (os.cpu_count() or 4) + 4)
MTIME_TOLERANCE = 2.0  # seconds; FAT/SMB timestamps are coarse
_GLOB_CHARS = set("*?[")
_COPIED, _SKIPPED, _FAILED, _CANCELLED = "copied", "skipped", "failed", "cancelled"
STATUS_PLANNED, STATUS_MISSING, STATUS_DUPLICATE = "planned", "missing", "duplicate"


# --------------------------------------------------------------------------------------
# Options and results
# --------------------------------------------------------------------------------------
@dataclass
class CopyOptions:
    layout: str = "flat"
    on_conflict: str = "update"
    workers: int = DEFAULT_WORKERS
    preserve_metadata: bool = True  # copy timestamps/permissions (shutil.copy2)
    retries: int = 2  # extra attempts for transient errors (network hiccups, locked files)
    dry_run: bool = False
    show_progress: bool = True
    report_file: PathLike | None = None  # write missing/failed entries to this file
    # --- embedding hooks ---
    log: Callable[[str], None] = field(default=print, repr=False)
    progress_callback: Callable[[int, int], None] | None = field(default=None, repr=False)
    cancel_event: threading.Event | None = field(default=None, repr=False)
    collect_records: bool = False

    def __post_init__(self) -> None:
        if self.layout not in LAYOUTS:
            raise ValueError(f"layout must be one of {LAYOUTS}, got {self.layout!r}")
        if self.on_conflict not in CONFLICT_POLICIES:
            raise ValueError(f"on_conflict must be one of {CONFLICT_POLICIES}, got {self.on_conflict!r}")
        if self.workers < 1:
            raise ValueError("workers must be >= 1")

    @property
    def cancelled(self) -> bool:
        return self.cancel_event is not None and self.cancel_event.is_set()


class CopyRecord(NamedTuple):
    source: str
    destination: str
    size: int
    status: str
    message: str


@dataclass
class CopyResult:
    planned: int = 0
    copied: int = 0
    skipped: int = 0
    bytes_copied: int = 0
    elapsed: float = 0.0
    cancelled: bool = False
    missing: list[str] = field(default_factory=list)  # list entries that matched nothing
    failed: list[tuple[str, str]] = field(default_factory=list)  # (path, error)
    duplicates: list[tuple[str, str]] = field(default_factory=list)  # (dropped source, kept source)
    records: list[CopyRecord] = field(default_factory=list)  # filled when collect_records=True

    @property
    def ok(self) -> bool:
        return not self.missing and not self.failed and not self.cancelled


@dataclass
class _Source:
    path: Path
    rel: Path  # destination-relative path used by the "preserve" layout
    size: int
    mtime: float


@dataclass
class _Task:
    src: Path
    dst: Path
    size: int
    mtime: float


# --------------------------------------------------------------------------------------
# List file reading
# --------------------------------------------------------------------------------------
def read_list_file(
    list_file: PathLike,
    list_format: str = "auto",
    column: int | str = 0,
    delimiter: str | None = None,
    skip_header: bool = False,
    encoding: str | None = None,
) -> list[str]:
    """Read entries (file/folder names or paths) from a list file.

    Args:
        list_file: Path to the list file.
        list_format: "auto" (by extension/content), "lines", "csv" or "json".
        column: CSV column index or header name; JSON object key. Ignored for "lines".
        delimiter: CSV delimiter. Auto-detected when None.
        skip_header: Skip the first CSV row (implied when `column` is a header name).
        encoding: Text encoding. When None, tries UTF-8 (with/without BOM), then cp1252.

    Returns:
        Cleaned, non-empty entries in file order (duplicates are kept here, removed later).
    """
    path = Path(list_file)
    if list_format not in LIST_FORMATS:
        raise ValueError(f"list_format must be one of {LIST_FORMATS}, got {list_format!r}")
    text = _read_text(path, encoding)
    fmt = _detect_format(path, text) if list_format == "auto" else list_format

    if fmt == "csv":
        if delimiter is None and path.suffix.lower() == ".tsv":
            delimiter = "\t"
        raw = _parse_csv(text, column, delimiter, skip_header)
    elif fmt == "json":
        raw = _parse_json(text, column)
    else:
        raw = (line for line in text.splitlines() if not line.lstrip().startswith("#"))

    return [entry for entry in (_clean_entry(r) for r in raw) if entry]


def _read_text(path: Path, encoding: str | None) -> str:
    if encoding:
        return path.read_text(encoding=encoding)
    try:
        return path.read_text(encoding="utf-8-sig")  # also strips a BOM if present
    except UnicodeDecodeError:
        return path.read_text(encoding="cp1252")


def _detect_format(path: Path, text: str) -> str:
    suffix = path.suffix.lower()
    if suffix in (".csv", ".tsv"):
        return "csv"
    if suffix == ".json":
        return "json"
    stripped = text.lstrip()
    if stripped[:1] in ("[", "{"):
        try:
            json.loads(stripped)
            return "json"
        except ValueError:
            pass
    return "lines"


def _parse_csv(text: str, column: int | str, delimiter: str | None, skip_header: bool) -> Iterator[str]:
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","  # single-column file or undetectable: treat as comma-separated
    rows = csv.reader(io.StringIO(text), delimiter=delimiter)

    if isinstance(column, str) and not column.isdigit():
        header = [h.strip().lower() for h in next(rows, [])]
        try:
            index = header.index(column.strip().lower())
        except ValueError:
            raise ValueError(f"Column {column!r} not found in CSV header: {header}") from None
    else:
        index = int(column)
        if skip_header:
            next(rows, None)

    for row in rows:
        if len(row) > index:
            yield row[index]


def _parse_json(text: str, column: int | str) -> Iterator[str]:
    """Supported shapes: ["a", "b"], [{"Name": "a"}, ...], [["Name", ...], ["a", ...]] (first row
    is the header when ``column`` is a name) and {"files": [...]} (first list value is used)."""
    data = json.loads(text)
    if isinstance(data, dict):  # e.g. {"files": [...]} -> use the first list found
        data = next((v for v in data.values() if isinstance(v, list)), None)
        if data is None:
            raise ValueError("The JSON object contains no list of entries.")
    if not isinstance(data, list):
        raise ValueError("The JSON list file must contain a list of entries (or an object holding one).")

    named = isinstance(column, str) and not column.strip().isdigit()
    key = column.strip() if named else ""
    index = 0 if named else int(column)
    header_index: int | None = None  # for lists of rows addressed by a header name

    for pos, item in enumerate(data):
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            if named:
                value = item.get(key)
                if value is None:  # tolerate different capitalisation of the key
                    value = next((v for k, v in item.items() if str(k).lower() == key.lower()), None)
            else:
                values = list(item.values())
                value = values[index] if index < len(values) else None
            if value is not None:
                yield str(value)
        elif isinstance(item, (list, tuple)):
            if named:
                if header_index is None:
                    if pos != 0:
                        continue  # header must be the first row
                    header = [str(h).strip().lower() for h in item]
                    if key.lower() not in header:
                        raise ValueError(f"Column {column!r} not found in the JSON header row: {header}")
                    header_index = header.index(key.lower())
                    continue  # the header row itself is not an entry
                i = header_index
            else:
                i = index
            if i < len(item) and item[i] is not None:
                yield str(item[i])
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            yield str(item)  # e.g. numeric profile IDs


def _clean_entry(entry: str) -> str:
    entry = entry.strip()
    if len(entry) >= 2 and entry[0] == entry[-1] and entry[0] in "\"'":
        entry = entry[1:-1].strip()  # "Copy as path" in Explorer adds quotes
    return entry


# --------------------------------------------------------------------------------------
# Source discovery
# --------------------------------------------------------------------------------------
def _matches(name: str, patterns: Sequence[str]) -> bool:
    # fnmatch normalises case on Windows, so matching is case-insensitive there
    return any(fnmatch.fnmatch(name, p) for p in patterns)


def _scan_folder(
    root: Path,
    rel_prefix: Path,
    patterns: Sequence[str],
    excludes: Sequence[str],
    recursive: bool,
    result: CopyResult,
) -> Iterator[_Source]:
    """Walk a folder with os.scandir (stat info comes for free on Windows, fast on shares)."""
    stack = [(root, rel_prefix)]
    while stack:
        folder, rel = stack.pop()
        try:
            entries = os.scandir(folder)
        except OSError as e:
            result.failed.append((str(folder), f"cannot read folder: {e}"))
            continue
        with entries:
            for entry in entries:
                try:
                    if _matches(entry.name, excludes):
                        continue
                    if entry.is_junction():
                        continue  # Windows junction: may point at an ancestor -> endless recursion
                    if entry.is_dir(follow_symlinks=False):
                        if recursive:
                            stack.append((Path(entry.path), rel / entry.name))
                    elif entry.is_file() and _matches(entry.name, patterns):
                        st = entry.stat()
                        yield _Source(Path(entry.path), rel / entry.name, st.st_size, st.st_mtime)
                except OSError as e:
                    result.failed.append((entry.path, str(e)))


def _resolve_entry(entry: str, source_dir: Path, extension: str | None) -> list[Path]:
    """Turn one list entry into existing paths: exact path, path + extension, or glob."""
    path = Path(entry)
    if not path.is_absolute():
        path = source_dir / path
    if path.exists():
        return [path]
    if extension and not path.name.lower().endswith(extension.lower()):
        with_ext = path.with_name(path.name + extension)
        if with_ext.exists():
            return [with_ext]
    if _GLOB_CHARS & set(entry):
        if Path(entry).is_absolute():
            anchor = Path(path.anchor)
            return sorted(anchor.glob(str(path.relative_to(anchor))))
        return sorted(source_dir.glob(entry))
    return []


def _rel_to(path: Path, base: Path) -> Path:
    try:
        return path.relative_to(base)
    except ValueError:
        return Path(path.name)  # outside the source folder: keep just the name


def _sources_from_list(
    entries: Iterable[str],
    source_dir: Path,
    extension: str | None,
    patterns: Sequence[str],
    excludes: Sequence[str],
    result: CopyResult,
) -> Iterator[_Source]:
    seen: set[str] = set()
    for entry in entries:
        key = os.path.normcase(entry)
        if key in seen:
            continue
        seen.add(key)
        matches = _resolve_entry(entry, source_dir, extension)
        if not matches:
            result.missing.append(entry)
            continue
        for match in matches:
            if match.is_dir():
                # a listed folder is copied completely (filtered by patterns/excludes)
                yield from _scan_folder(match, _rel_to(match, source_dir), patterns, excludes, True, result)
            else:
                try:
                    st = match.stat()
                except OSError as e:
                    result.failed.append((str(match), str(e)))
                    continue
                yield _Source(match, _rel_to(match, source_dir), st.st_size, st.st_mtime)


# --------------------------------------------------------------------------------------
# Planning and execution
# --------------------------------------------------------------------------------------
def _unique_name(dst: Path, reserved: dict[str, Path]) -> Path:
    i = 1
    while True:
        candidate = dst.with_name(f"{dst.stem} ({i}){dst.suffix}")
        if os.path.normcase(str(candidate)) not in reserved and not candidate.exists():
            return candidate
        i += 1


def _plan(sources: Iterable[_Source], dest: Path, opts: CopyOptions, result: CopyResult) -> list[_Task]:
    """Map sources to destinations, single-threaded, so no two workers ever write the same file."""
    tasks: list[_Task] = []
    seen_src: set[str] = set()
    reserved: dict[str, Path] = {}  # normcased destination -> source that claimed it

    for src in sources:
        if opts.cancelled:
            result.cancelled = True
            break
        src_key = os.path.normcase(str(src.path))
        if src_key in seen_src:
            continue
        seen_src.add(src_key)

        dst = dest / (src.rel if opts.layout == "preserve" else src.path.name)
        dst_key = os.path.normcase(str(dst))
        if opts.on_conflict == "overwrite" and os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(src.path)):
            # Copying a file onto itself (destination == source folder). On Windows copy2 uses
            # CopyFile2, which fails with a sharing violation instead of SameFileError.
            result.failed.append((str(src.path), "source and destination are the same file"))
            continue
        if opts.on_conflict == "rename":
            if dst_key in reserved or dst.exists():
                dst = _unique_name(dst, reserved)
                dst_key = os.path.normcase(str(dst))
        elif dst_key in reserved:
            # flat layout: two different files with the same name -> keep the first one
            result.duplicates.append((str(src.path), str(reserved[dst_key])))
            continue

        reserved[dst_key] = src.path
        tasks.append(_Task(src.path, dst, src.size, src.mtime))
    return tasks


def _copy_one(task: _Task, opts: CopyOptions) -> tuple[str, _Task, str | None]:
    """Runs in a pool thread. Must not touch shared state - it only returns its outcome."""
    if opts.cancelled:
        return _CANCELLED, task, None
    if opts.on_conflict in ("skip", "update"):
        try:
            st = os.stat(task.dst)
        except OSError:
            st = None
        if st is not None:
            if opts.on_conflict == "skip":
                return _SKIPPED, task, "destination exists"
            if st.st_size == task.size and st.st_mtime >= task.mtime - MTIME_TOLERANCE:
                return _SKIPPED, task, "already up to date"

    copy_fn = shutil.copy2 if opts.preserve_metadata else shutil.copyfile
    error: OSError | None = None
    for attempt in range(opts.retries + 1):
        try:
            copy_fn(task.src, task.dst)
            return _COPIED, task, None
        except FileNotFoundError as e:  # source vanished or destination folder missing
            return _FAILED, task, str(e)
        except shutil.SameFileError:  # destination is the source itself - retrying can't help
            return _FAILED, task, "source and destination are the same file"
        except OSError as e:
            error = e
            if attempt < opts.retries and not opts.cancelled:
                time.sleep(0.5 * (attempt + 1))
            else:
                break
    return _FAILED, task, str(error)


class _Progress:
    """Reports to the progress_callback if set, else tqdm, else a minimal one-line counter."""

    def __init__(self, total: int, opts: CopyOptions):
        self.total, self.done = total, 0
        self.callback = opts.progress_callback
        enabled = opts.show_progress and self.callback is None
        self.bar = tqdm(total=total, desc="Copying", unit="file") if (enabled and tqdm) else None
        self.plain = enabled and tqdm is None
        if self.callback:
            self.callback(0, total)

    def update(self) -> None:
        self.done += 1
        if self.callback:
            self.callback(self.done, self.total)
        elif self.bar:
            self.bar.update(1)
        elif self.plain and (self.done == self.total or self.done % 50 == 0):
            print(f"\r  {self.done}/{self.total} files", end="", flush=True)

    def close(self) -> None:
        if self.bar:
            self.bar.close()
        elif self.plain and self.total:
            print()


def _record(result: CopyResult, opts: CopyOptions, src: str, dst: str, size: int, status: str, msg: str = "") -> None:
    if opts.collect_records:
        result.records.append(CopyRecord(src, dst, size, status, msg))


def _execute(tasks: list[_Task], opts: CopyOptions, result: CopyResult) -> None:
    if opts.dry_run:
        for t in tasks:
            if not opts.collect_records:
                opts.log(f"  [dry-run] {t.src} -> {t.dst}")
            _record(result, opts, str(t.src), str(t.dst), t.size, STATUS_PLANNED)
        return
    if result.cancelled:
        return

    for folder in sorted({t.dst.parent for t in tasks}):
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            opts.log(f"  ! cannot create folder {folder}: {e}")  # its files will fail and be reported

    # largest files first so one big file doesn't become the long tail at the end
    tasks.sort(key=lambda t: t.size, reverse=True)
    progress = _Progress(len(tasks), opts)
    pool = ThreadPoolExecutor(max_workers=min(opts.workers, max(1, len(tasks))))
    try:
        futures = [pool.submit(_copy_one, t, opts) for t in tasks]
        for future in as_completed(futures):
            status, task, error = future.result()
            if status == _COPIED:
                result.copied += 1
                result.bytes_copied += task.size
            elif status == _SKIPPED:
                result.skipped += 1
            elif status == _CANCELLED:
                result.cancelled = True
            else:
                result.failed.append((str(task.src), error or "unknown error"))
            _record(result, opts, str(task.src), str(task.dst), task.size, status, error or "")
            progress.update()
    except KeyboardInterrupt:
        opts.log("\nInterrupted - cancelling pending copies...")
        pool.shutdown(wait=True, cancel_futures=True)
        raise
    finally:
        pool.shutdown(wait=True)
        progress.close()


def _run(label: str, sources: Iterable[_Source], dest_dir: PathLike, opts: CopyOptions, result: CopyResult) -> CopyResult:
    dest = Path(dest_dir)
    start = time.perf_counter()
    opts.log(f"\n=== {label} -> {dest}")
    tasks = _plan(sources, dest, opts, result)
    result.planned = len(tasks)
    opts.log(f"  {len(tasks)} file(s) to process, {_fmt_size(sum(t.size for t in tasks))} total")
    _execute(tasks, opts, result)
    if opts.collect_records:
        for entry in result.missing:
            _record(result, opts, entry, "", 0, STATUS_MISSING, "no matching file or folder")
        for src, kept in result.duplicates:
            _record(result, opts, src, "", 0, STATUS_DUPLICATE, f"same name as {kept}")
    result.elapsed = time.perf_counter() - start
    _print_summary(result, opts)
    if opts.report_file:
        _write_report(Path(opts.report_file), label, result, opts)
    return result


# --------------------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------------------
def copy_from_list(
    list_file: PathLike,
    dest_dir: PathLike,
    source_dir: PathLike | None = None,
    *,
    extension: str | None = None,
    list_format: str = "auto",
    column: int | str = 0,
    delimiter: str | None = None,
    skip_header: bool = False,
    encoding: str | None = None,
    patterns: Sequence[str] = ("*",),
    excludes: Sequence[str] = (),
    options: CopyOptions | None = None,
    **option_kwargs,
) -> CopyResult:
    """Copy every file/folder listed in `list_file` into `dest_dir`.

    Args:
        list_file: List file (txt, csv, tsv, json, or any line-based text file).
        dest_dir: Destination folder (created if missing).
        source_dir: Folder that relative entries are resolved against.
            Defaults to the list file's folder. Absolute entries are used as-is.
        extension: Appended to entries that don't exist as written, e.g. ".xml" for
            profile names listed without extension.
        list_format, column, delimiter, skip_header, encoding: see `read_list_file`.
        patterns / excludes: name filters applied to files inside listed folders.
        options: CopyOptions; or pass its fields directly (layout="flat", workers=16, ...).
    """
    opts = options or CopyOptions(**option_kwargs)
    list_path = Path(list_file)
    src_root = Path(source_dir) if source_dir else list_path.parent
    if extension and not extension.startswith("."):
        extension = "." + extension

    result = CopyResult()
    entries = read_list_file(list_path, list_format, column, delimiter, skip_header, encoding)
    opts.log(f"\nRead {len(entries)} entr{'y' if len(entries) == 1 else 'ies'} from {list_path.name}")
    sources = _sources_from_list(entries, src_root, extension, patterns, excludes, result)
    return _run(f"List {list_path.name} (source: {src_root})", sources, dest_dir, opts, result)


def copy_from_folder(
    source_dir: PathLike,
    dest_dir: PathLike,
    *,
    patterns: Sequence[str] = ("*",),
    excludes: Sequence[str] = (),
    recursive: bool = True,
    options: CopyOptions | None = None,
    **option_kwargs,
) -> CopyResult:
    """Copy files from `source_dir` to `dest_dir`.

    Args:
        source_dir: Folder to copy from (local or UNC network path).
        dest_dir: Destination folder (created if missing).
        patterns: File name globs to include, e.g. ["*.xml", "*.log"].
        excludes: File/folder name globs to skip, e.g. ["*.tmp", "Archive"].
        recursive: Include subfolders.
        options: CopyOptions; or pass its fields directly (layout="preserve", workers=16, ...).
    """
    opts = options or CopyOptions(**option_kwargs)
    src = Path(source_dir)
    result = CopyResult()
    if not src.is_dir():
        opts.log(f"Source folder does not exist: {src}")
        result.failed.append((str(src), "source folder does not exist"))
        return result
    sources = _scan_folder(src, Path(), list(patterns), list(excludes), recursive, result)
    return _run(f"Folder {src} [{', '.join(patterns)}]", sources, dest_dir, opts, result)


# --------------------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------------------
def _fmt_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024 or unit == "TB":
            return f"{num:.1f} {unit}" if unit != "B" else f"{int(num)} B"
        num /= 1024
    return f"{num:.1f} TB"


format_size = _fmt_size  # public alias (used by the GUI)


def _print_summary(r: CopyResult, opts: CopyOptions, limit: int = 20) -> None:
    log = opts.log
    if opts.dry_run:
        log(f"  Dry run: {r.planned} file(s) would be processed, nothing was copied.")
    else:
        speed = r.bytes_copied / r.elapsed if r.elapsed > 0 else 0
        log(
            f"  Done in {r.elapsed:.1f}s: {r.copied} copied ({_fmt_size(r.bytes_copied)}, "
            f"{_fmt_size(speed)}/s), {r.skipped} skipped, {len(r.missing)} missing, {len(r.failed)} failed"
        )
    if r.cancelled:
        log("  Cancelled by user - remaining files were not copied.")
    for title, items in (
        ("Not found", r.missing),
        ("Failed", [f"{p}: {e}" for p, e in r.failed]),
        ("Same name, not copied (use layout='preserve' or on_conflict='rename')",
         [f"{p} (kept {k})" for p, k in r.duplicates]),
    ):
        if items:
            log(f"  {title} ({len(items)}):")
            for item in items[:limit]:
                log(f"    - {item}")
            if len(items) > limit:
                log(f"    ... and {len(items) - limit} more" + ("" if opts.report_file else " (use report_file)"))


def _write_report(path: Path, label: str, r: CopyResult, opts: CopyOptions) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(f"# {time.strftime('%Y-%m-%d %H:%M:%S')} {label}\n")
        f.write(f"# copied={r.copied} skipped={r.skipped} missing={len(r.missing)} failed={len(r.failed)}\n")
        for entry in r.missing:
            f.write(f"MISSING\t{entry}\n")
        for p, e in r.failed:
            f.write(f"FAILED\t{p}\t{e}\n")
        for p, k in r.duplicates:
            f.write(f"DUPLICATE\t{p}\t{k}\n")
        f.write("\n")
    opts.log(f"  Report written to {path}")


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dest", required=True, help="destination folder")
    common.add_argument("--layout", choices=LAYOUTS, default="flat", help="flat (default) or preserve folder structure")
    common.add_argument("--on-conflict", choices=CONFLICT_POLICIES, default="update", help="existing destination files (default: update)")
    common.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help=f"parallel copy threads (default: {DEFAULT_WORKERS})")
    common.add_argument("--pattern", action="append", dest="patterns", help="include glob, repeatable (default: *)")
    common.add_argument("--exclude", action="append", dest="excludes", default=[], help="exclude glob, repeatable")
    common.add_argument("--no-metadata", action="store_true", help="don't copy timestamps/permissions")
    common.add_argument("--retries", type=int, default=2, help="retries per file on transient errors (default: 2)")
    common.add_argument("--dry-run", action="store_true", help="show what would be copied")
    common.add_argument("--no-progress", action="store_true", help="hide the progress bar")
    common.add_argument("--report", help="append missing/failed entries to this file")

    parser = argparse.ArgumentParser(description="Fast multithreaded file copier.", formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)

    p_list = sub.add_parser("list", parents=[common], help="copy files/folders named in a list file")
    p_list.add_argument("list_file", help="txt / csv / tsv / json / any line-based text file")
    p_list.add_argument("--src", help="folder relative entries are resolved against (default: list file's folder)")
    p_list.add_argument("--ext", help="extension appended to entries that don't exist as written, e.g. .xml")
    p_list.add_argument("--format", choices=LIST_FORMATS, default="auto", help="list file format (default: auto)")
    p_list.add_argument("--column", default="0", help="CSV column index or header name / JSON key (default: 0)")
    p_list.add_argument("--delimiter", help="CSV delimiter (default: auto-detect)")
    p_list.add_argument("--skip-header", action="store_true", help="skip the first CSV row")
    p_list.add_argument("--encoding", help="list file encoding (default: utf-8, fallback cp1252)")

    p_folder = sub.add_parser("folder", parents=[common], help="copy files from a source folder")
    p_folder.add_argument("--src", required=True, help="source folder")
    p_folder.add_argument("--no-recursive", action="store_true", help="only the top-level folder")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    opts = CopyOptions(
        layout=args.layout,
        on_conflict=args.on_conflict,
        workers=args.workers,
        preserve_metadata=not args.no_metadata,
        retries=args.retries,
        dry_run=args.dry_run,
        show_progress=not args.no_progress,
        report_file=args.report,
    )
    patterns = args.patterns or ["*"]
    if args.mode == "list":
        column = int(args.column) if args.column.isdigit() else args.column
        result = copy_from_list(
            args.list_file, args.dest, args.src,
            extension=args.ext, list_format=args.format, column=column, delimiter=args.delimiter,
            skip_header=args.skip_header, encoding=args.encoding,
            patterns=patterns, excludes=args.excludes, options=opts,
        )
    else:
        result = copy_from_folder(
            args.src, args.dest,
            patterns=patterns, excludes=args.excludes, recursive=not args.no_recursive, options=opts,
        )
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
