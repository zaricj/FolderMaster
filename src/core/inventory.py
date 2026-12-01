"""
File inventory: scan a folder tree and return a typed pandas DataFrame of files (and folders).

Ported from tools/fileinventory/workers/file_worker.py and made Qt-free:
  * os.scandir walk (stat info is free on Windows; much faster than Path.rglob + stat)
  * case-insensitive, comma-separated include/exclude patterns
  * optional folder rows with recursive item count and total size
  * optional line counting, parallelised with a thread pool (I/O bound)
  * typed columns (int sizes, datetime timestamps) so sorting and Excel export are correct
"""
from __future__ import annotations

import fnmatch
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.core.task_context import TaskContext

TYPE_FILE, TYPE_FOLDER = "File", "Folder"

COLUMNS = ["Type", "Name", "Extension", "Folder", "Path", "Size", "File Count", "Lines", "Created", "Modified"]


@dataclass
class InventoryOptions:
    root: str
    patterns: list[str]
    excludes: list[str]
    recursive: bool = True
    include_folders: bool = False
    count_lines: bool = False
    include_hidden: bool = True
    workers: int = min(32, (os.cpu_count() or 4) + 4)


def split_patterns(text: str, default: str = "*") -> list[str]:
    """'*.log, *.txt;*.csv' -> ['*.log', '*.txt', '*.csv']"""
    parts = [p.strip() for chunk in text.split(";") for p in chunk.split(",")]
    parts = [p for p in parts if p]
    return parts or ([default] if default else [])


def _matches(name: str, patterns: list[str]) -> bool:
    lower = name.lower()
    return any(fnmatch.fnmatchcase(lower, p) for p in patterns)


def _created(st: os.stat_result) -> float:
    birth = getattr(st, "st_birthtime", None)  # Windows (3.12+) and macOS
    if birth:
        return birth
    return st.st_ctime if os.name == "nt" else st.st_mtime


def _to_datetime(epoch: float) -> datetime | None:
    try:
        return datetime.fromtimestamp(epoch)
    except (OverflowError, OSError, ValueError):
        return None


def _is_hidden(entry: os.DirEntry) -> bool:
    if entry.name.startswith("."):
        return True
    attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attrs & 0x2)  # FILE_ATTRIBUTE_HIDDEN


def count_lines(path: str, chunk: int = 1 << 20) -> int | None:
    """Count newline characters by streaming binary chunks (handles huge files)."""
    try:
        total = 0
        last = b""
        with open(path, "rb") as f:
            while block := f.read(chunk):
                total += block.count(b"\n")
                last = block
        if last and not last.endswith(b"\n"):
            total += 1  # last line without trailing newline still counts
        return total
    except OSError:
        return None


def scan_inventory(opts: InventoryOptions, ctx: TaskContext | None = None) -> pd.DataFrame:
    """Walk ``opts.root`` and return one row per matching file (plus folder rows if requested)."""
    ctx = ctx or TaskContext()
    root = Path(opts.root).expanduser()
    if not root.is_dir():
        raise FileNotFoundError(f"Folder does not exist: {root}")

    patterns = [p.lower() for p in (opts.patterns or ["*"])]
    excludes = [p.lower() for p in opts.excludes]

    files: list[list] = []
    folders: list[list] = []
    folder_rows: dict[str, list] = {}  # folder path -> its row, to accumulate totals
    errors = 0
    scanned = 0

    ctx.log(f"Scanning {root} ...")
    stack: list[tuple[str, list[str]]] = [(str(root), [])]  # (folder, ancestor folder keys)
    while stack:
        ctx.raise_if_cancelled()
        folder, ancestors = stack.pop()
        try:
            it = os.scandir(folder)
        except OSError as e:
            errors += 1
            ctx.log(f"  ! cannot read {folder}: {e.strerror or e}")
            continue
        with it:
            for entry in it:
                scanned += 1
                if scanned % 500 == 0:
                    ctx.progress(scanned, 0)  # total unknown while walking: busy bar + item count
                    ctx.raise_if_cancelled()
                try:
                    if excludes and _matches(entry.name, excludes):
                        continue
                    if not opts.include_hidden and _is_hidden(entry):
                        continue
                    if entry.is_junction():
                        # Windows junctions report is_dir(follow_symlinks=False) == True; following
                        # them can loop forever (a junction pointing at an ancestor). Treated like
                        # symlinks, which are skipped as well.
                        continue
                    st = entry.stat(follow_symlinks=False)
                    if entry.is_dir(follow_symlinks=False):
                        chain = ancestors
                        if opts.include_folders:
                            row = [TYPE_FOLDER, entry.name, "", folder, entry.path,
                                   0 if opts.recursive else None, 0 if opts.recursive else None, None,
                                   _to_datetime(_created(st)), _to_datetime(st.st_mtime)]
                            folders.append(row)
                            folder_rows[entry.path] = row
                            chain = ancestors + [entry.path]
                        if opts.recursive:
                            stack.append((entry.path, chain))
                    elif entry.is_file(follow_symlinks=False):
                        for key in ancestors:  # roll this file up into every listed parent folder
                            row = folder_rows[key]
                            row[5] += st.st_size
                            row[6] += 1
                        if _matches(entry.name, patterns):
                            name = entry.name
                            ext = os.path.splitext(name)[1].lower()
                            files.append([TYPE_FILE, name, ext, folder, entry.path, st.st_size, None, None,
                                          _to_datetime(_created(st)), _to_datetime(st.st_mtime)])
                except OSError as e:
                    errors += 1
                    ctx.log(f"  ! {entry.path}: {e.strerror or e}")

    ctx.log(f"Found {len(files)} matching file(s)" + (f" and {len(folders)} folder(s)" if opts.include_folders else ""))

    if opts.count_lines and files:
        _count_lines_parallel(files, opts.workers, ctx)

    df = pd.DataFrame(folders + files, columns=COLUMNS)
    df["Size"] = df["Size"].astype("Int64")
    df["File Count"] = df["File Count"].astype("Int64")
    df["Lines"] = df["Lines"].astype("Int64")
    df["Created"] = pd.to_datetime(df["Created"])
    df["Modified"] = pd.to_datetime(df["Modified"])

    df = df[["Type", "Name", "Extension", "Size", "File Count", "Lines", "Modified", "Created", "Folder", "Path"]]
    if not opts.include_folders:
        df = df.drop(columns=["Type", "File Count"])
    if not opts.count_lines:
        df = df.drop(columns=["Lines"])

    if errors:
        ctx.log(f"{errors} item(s) could not be read (see messages above)")
    return df.reset_index(drop=True)


def _count_lines_parallel(files: list[list], workers: int, ctx: TaskContext) -> None:
    total = len(files)
    ctx.log(f"Counting lines in {total} file(s) using {workers} threads ...")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(count_lines, row[4]): row for row in files}
        try:
            for done, future in enumerate(as_completed(futures), 1):
                futures[future][7] = future.result()  # rows are only mutated here, in this thread
                ctx.progress(done, total)
                if ctx.cancelled:
                    break
        finally:
            if ctx.cancelled:
                for f in futures:
                    f.cancel()
    ctx.raise_if_cancelled()
