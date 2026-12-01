"""
Folder organisation: plan and execute file moves into sub-folders.

Planning is separated from execution so the GUI can show a preview table before anything is
touched, and every executed move is recorded so it can be undone.

Strategies
----------
rules    : the user's batch rules (extension list -> target folder)       [original FolderMaster]
category : built-in categories (Images, Documents, Archives, ...)
date     : modification date, e.g. "2026/2026-11"

Undo safety
-----------
* Every record lists the folders its move had to create, so undo removes only folders the run
  created - never folders the user already had (even if they are empty afterwards).
* With the "overwrite" policy the replaced file is not deleted: it is moved into a hidden backup
  folder (``BACKUP_DIR_NAME``) inside the organised folder, and undo puts it back. Once the run
  can no longer be undone, ``discard_backups`` deletes those backups.
"""
from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePath
from typing import NamedTuple

from src.core.task_context import TaskContext

CONFLICT_POLICIES = ("rename", "skip", "overwrite")
BACKUP_DIR_NAME = ".foldermaster-overwritten"
DATE_FORMATS = {
    "Year / Month  (2026/2026-11)": "%Y/%Y-%m",
    "Year  (2026)": "%Y",
    "Year-Month  (2026-11)": "%Y-%m",
}

CATEGORIES: dict[str, list[str]] = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".svg", ".ico", ".raw"],
    "Documents": [".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".tex"],
    "Spreadsheets": [".xls", ".xlsx", ".xlsm", ".ods", ".csv", ".tsv"],
    "Presentations": [".ppt", ".pptx", ".odp", ".key"],
    "Data": [".xml", ".json", ".yaml", ".yml", ".edi", ".edifact", ".x12", ".sql", ".db", ".sqlite", ".parquet"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"],
    "Audio": [".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"],
    "Video": [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v"],
    "Code": [".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".html", ".css", ".ps1", ".sh", ".bat"],
    "Executables": [".exe", ".msi", ".dll", ".appx", ".msix"],
    "Logs": [".log", ".out", ".err"],
}
OTHER_CATEGORY = "Other"


@dataclass
class PlannedMove:
    source: Path
    target_dir: Path
    group: str  # rule / category / date bucket that selected the file

    @property
    def destination(self) -> Path:
        return self.target_dir / self.source.name


class MoveRecord(NamedTuple):
    source: str
    destination: str
    group: str
    status: str  # planned | moved | skipped | failed | restored | cancelled
    message: str
    backup: str = ""  # where the file replaced by "overwrite" is kept until undo is no longer possible
    created_dirs: tuple[str, ...] = ()  # folders this move created (undo may remove them again)


# --------------------------------------------------------------------------------------
# Matching helpers
# --------------------------------------------------------------------------------------
def normalize_extensions(extensions: list[str]) -> tuple[set[str], bool]:
    """['*.TXT', 'csv', '.*'] -> ({'.txt', '.csv'}, match_all=True)"""
    normalized: set[str] = set()
    match_all = False
    for ext in extensions:
        ext = ext.strip().lower().lstrip("*")
        if ext in ("", ".", ".*", "*"):
            match_all = True
            continue
        normalized.add(ext if ext.startswith(".") else "." + ext)
    return normalized, match_all


def _has_extension(name: str, extensions: Iterable[str]) -> bool:
    """Suffix match that also handles multi-part extensions such as ".tar.gz".

    ``Path.suffix`` would only give ".gz". A name that *is* the extension (".txt") has no
    extension, matching ``Path.suffix`` semantics.
    """
    lower = name.lower()
    return any(len(lower) > len(ext) and lower.endswith(ext) for ext in extensions)


def validate_rule_folder(folder: str) -> str | None:
    """Return an error message if ``folder`` would lead outside the organised folder, else None."""
    path = PurePath(folder)
    if path.drive or path.root or folder.startswith(("/", "\\")):
        return "The target folder must be a sub-folder name or relative path, not an absolute path."
    if ".." in path.parts:
        return 'The target folder must not contain "..".'
    return None


def _top_level_files(source: Path, include_hidden: bool) -> list[Path]:
    files = []
    with os.scandir(source) as it:
        for entry in it:
            if not entry.is_file(follow_symlinks=False):
                continue
            if not include_hidden and entry.name.startswith("."):
                continue
            files.append(Path(entry.path))
    return sorted(files, key=lambda p: p.name.lower())


def _safe_folder_name(name: str) -> str:
    cleaned = "".join("_" if c in '<>:"\\|?*' else c for c in name).strip().strip(".")
    return cleaned or "Unnamed"


# --------------------------------------------------------------------------------------
# Planning
# --------------------------------------------------------------------------------------
def plan_by_rules(source: str | Path, rules: list[dict], include_hidden: bool = False) -> list[PlannedMove]:
    """Each rule: {"rule_name": str, "extensions": [...], "folder": str}. First matching rule wins.

    Raises ValueError if a rule's folder points outside ``source`` (absolute path or "..").
    """
    source = Path(source)
    compiled = []
    for rule in rules:
        exts, match_all = normalize_extensions(rule.get("extensions", []))
        folder = (rule.get("folder") or "").strip() or rule["rule_name"]
        error = validate_rule_folder(folder)
        if error:
            raise ValueError(f"Rule '{rule['rule_name']}': {error} (folder: {folder!r})")
        compiled.append((rule["rule_name"], exts, match_all, source / folder))

    moves: list[PlannedMove] = []
    for file in _top_level_files(source, include_hidden):
        for name, exts, match_all, target in compiled:
            if match_all or _has_extension(file.name, exts):
                if target != file.parent:  # never "move" a file into the folder it is already in
                    moves.append(PlannedMove(file, target, name))
                break
    return moves


def plan_by_category(source: str | Path, include_other: bool = True, include_hidden: bool = False) -> list[PlannedMove]:
    source = Path(source)
    lookup = {ext: cat for cat, exts in CATEGORIES.items() for ext in exts}
    moves = []
    for file in _top_level_files(source, include_hidden):
        category = lookup.get(file.suffix.lower())
        if category is None:
            if not include_other:
                continue
            category = OTHER_CATEGORY
        moves.append(PlannedMove(file, source / category, category))
    return moves


def plan_by_date(source: str | Path, folder_format: str = "%Y/%Y-%m", include_hidden: bool = False) -> list[PlannedMove]:
    source = Path(source)
    moves = []
    for file in _top_level_files(source, include_hidden):
        try:
            stamp = datetime.fromtimestamp(file.stat().st_mtime)
        except (OSError, ValueError, OverflowError):
            continue
        bucket = stamp.strftime(folder_format)
        target = source.joinpath(*[_safe_folder_name(p) for p in bucket.split("/")])
        moves.append(PlannedMove(file, target, bucket))
    return moves


def preview_records(moves: list[PlannedMove], conflict: str) -> list[MoveRecord]:
    records = []
    for move in moves:
        dst = move.destination
        exists = dst.exists()
        if exists and conflict == "skip":
            msg = "destination exists - will be skipped"
        elif exists and conflict == "overwrite" and dst.is_dir():
            msg = "a folder with this name exists - cannot be overwritten"
        elif exists and conflict == "overwrite":
            msg = "destination exists - will be overwritten (restored by undo)"
        elif exists:
            msg = "destination exists - will be renamed"
        else:
            msg = ""
        records.append(MoveRecord(str(move.source), str(dst), move.group, "planned", msg))
    return records


# --------------------------------------------------------------------------------------
# Execution
# --------------------------------------------------------------------------------------
def _unique_destination(dst: Path) -> Path:
    i = 1
    while True:
        candidate = dst.with_name(f"{dst.stem} ({i}){dst.suffix}")
        if not candidate.exists():
            return candidate
        i += 1


def _make_dirs(folder: Path) -> list[Path]:
    """mkdir -p that returns the folders it actually created (outermost first)."""
    missing: list[Path] = []
    current = folder
    while not current.exists() and current != current.parent:
        missing.append(current)
        current = current.parent
    folder.mkdir(parents=True, exist_ok=True)
    return list(reversed(missing))


def _remove_empty_dirs(folders: Iterable[str | Path]) -> None:
    """rmdir each folder (deepest first) if it is empty; non-empty folders are left alone."""
    for folder in sorted({Path(f) for f in folders}, key=lambda p: len(p.parts), reverse=True):
        try:
            folder.rmdir()
        except OSError:
            pass


def _hide_on_windows(path: Path) -> None:
    if sys.platform == "win32":
        import ctypes

        FILE_ATTRIBUTE_HIDDEN = 0x2
        ctypes.windll.kernel32.SetFileAttributesW(str(path), FILE_ATTRIBUTE_HIDDEN)


def _backup_slot(root: Path, run_id: str, index: int, name: str) -> tuple[Path, list[Path]]:
    """Path for the backup of an overwritten file; creates (and reports) the backup folders."""
    backup_root = root / BACKUP_DIR_NAME
    is_new_root = not backup_root.exists()
    created = _make_dirs(backup_root / run_id)
    if is_new_root:
        _hide_on_windows(backup_root)
    return backup_root / run_id / f"{index:06d}_{name}", created


def execute_moves(moves: list[PlannedMove], conflict: str = "rename", ctx: TaskContext | None = None) -> list[MoveRecord]:
    """Move files according to ``moves``. Runs sequentially: moves within one volume are cheap
    renames, and sequential execution keeps conflict resolution race-free."""
    if conflict not in CONFLICT_POLICIES:
        raise ValueError(f"conflict must be one of {CONFLICT_POLICIES}")
    ctx = ctx or TaskContext()
    records: list[MoveRecord] = []
    total = len(moves)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    ctx.progress(0, total)

    for done, move in enumerate(moves, 1):
        if ctx.cancelled:
            ctx.log("Cancelled - remaining files were left in place.")
            break
        src, dst = move.source, move.destination
        created: list[Path] = []
        backup: Path | None = None
        try:
            if not src.exists():
                records.append(MoveRecord(str(src), str(dst), move.group, "skipped", "source no longer exists"))
                continue
            created = _make_dirs(move.target_dir)
            message = ""
            if dst.exists():
                if conflict == "skip":
                    records.append(MoveRecord(str(src), str(dst), move.group, "skipped", "destination exists",
                                              created_dirs=tuple(map(str, created))))
                    _remove_empty_dirs(created)
                    continue
                if conflict == "rename":
                    dst = _unique_destination(dst)
                    message = f"renamed to {dst.name}"
                elif dst.is_dir():
                    raise IsADirectoryError(0, "a folder with this name exists - cannot be overwritten")
                else:
                    # Keep the replaced file so undo can restore it (moved, never deleted here).
                    backup, backup_dirs = _backup_slot(src.parent, run_id, done, dst.name)
                    created += backup_dirs
                    os.replace(dst, backup)
                    message = "overwrote existing file"
            try:
                shutil.move(str(src), str(dst))
            except OSError as e:
                if backup is not None:
                    try:
                        os.replace(backup, dst)  # put the original destination file back
                    except OSError:
                        reason = e.strerror or str(e)
                        raise OSError(e.errno, f"{reason}; the existing file is kept at {backup}") from e
                raise
            records.append(MoveRecord(str(src), str(dst), move.group, "moved", message,
                                      str(backup) if backup else "", tuple(map(str, created))))
        except OSError as e:
            records.append(MoveRecord(str(src), str(dst), move.group, "failed", e.strerror or str(e)))
            _remove_empty_dirs(created)  # don't leave folders behind for a move that didn't happen
        finally:
            ctx.progress(done, total)

    moved = sum(r.status == "moved" for r in records)
    ctx.log(f"Moved {moved} of {total} file(s).")
    return records


def undo_moves(records: list[MoveRecord], ctx: TaskContext | None = None) -> list[MoveRecord]:
    """Move every successfully moved file back, restore overwritten files, and remove the folders
    the run created if they are empty now. Stops early (status "cancelled") when cancelled."""
    ctx = ctx or TaskContext()
    to_restore = [r for r in records if r.status == "moved"]
    results: list[MoveRecord] = []
    created_dirs: set[str] = set()
    total = len(to_restore)
    ctx.progress(0, total)

    for done, rec in enumerate(reversed(to_restore), 1):
        if ctx.cancelled:
            results.append(rec._replace(status="cancelled", message="undo cancelled - not restored"))
            continue
        src, dst = Path(rec.source), Path(rec.destination)
        try:
            if not dst.exists():
                results.append(rec._replace(status="failed", message="file is no longer at its new location"))
            elif src.exists():
                results.append(rec._replace(status="failed", message="original location is occupied"))
            else:
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
                results.append(_restore_backup(rec))
                created_dirs.update(rec.created_dirs)
        except OSError as e:
            results.append(rec._replace(status="failed", message=e.strerror or str(e)))
        ctx.progress(done, total)

    _remove_empty_dirs(created_dirs)
    _remove_empty_dirs(_backup_dirs_of(records))
    if ctx.cancelled:
        ctx.log("Undo cancelled - the remaining files can still be restored with \"Undo last run\".")
    restored = sum(r.status == "restored" for r in results)
    ctx.log(f"Restored {restored} of {total} file(s).")
    return results


def _restore_backup(rec: MoveRecord) -> MoveRecord:
    """After the moved file went back, put the file it had overwritten back in place."""
    if not rec.backup:
        return rec._replace(status="restored", message="")
    backup, dst = Path(rec.backup), Path(rec.destination)
    try:
        if not backup.exists():
            message = "overwritten file could not be restored: backup is missing"
        elif dst.exists():
            message = f"overwritten file not restored (location occupied) - it is kept at {backup}"
        else:
            os.replace(backup, dst)
            return rec._replace(status="restored", message="overwritten file restored", backup="")
    except OSError as e:
        message = f"overwritten file not restored ({e.strerror or e}) - it is kept at {backup}"
    # Detach the backup from the record so discard_backups() never deletes a file we couldn't restore.
    return rec._replace(status="restored", message=message, backup="")


def remaining_after_undo(results: list[MoveRecord]) -> list[MoveRecord]:
    """Records that undo could not restore (failed or cancelled), ready for another undo attempt."""
    pending = [r._replace(status="moved", message="") for r in results if r.status in ("failed", "cancelled")]
    pending.reverse()  # undo_moves processes in reverse; return them in the original run order
    return pending


def _backup_dirs_of(records: Iterable[MoveRecord]) -> set[Path]:
    dirs: set[Path] = set()
    for r in records:
        if r.backup:
            run_dir = Path(r.backup).parent
            dirs.update((run_dir, run_dir.parent))  # <root>/.foldermaster-overwritten/<run-id>
    return dirs


def discard_backups(records: Iterable[MoveRecord]) -> None:
    """Delete the backups of overwritten files once the run can no longer be undone."""
    records = list(records)
    for r in records:
        if r.backup:
            try:
                Path(r.backup).unlink(missing_ok=True)
            except OSError:
                pass
    _remove_empty_dirs(_backup_dirs_of(records))
