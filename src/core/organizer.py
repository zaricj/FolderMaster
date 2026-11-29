"""
Folder organisation: plan and execute file moves into sub-folders.

Planning is separated from execution so the GUI can show a preview table before anything is
touched, and every executed move is recorded so it can be undone.

Strategies
----------
rules    : the user's batch rules (extension list -> target folder)       [original FolderMaster]
category : built-in categories (Images, Documents, Archives, ...)
date     : modification date, e.g. "2026/2026-11"
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from src.core.task_context import TaskContext

CONFLICT_POLICIES = ("rename", "skip", "overwrite")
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
    status: str  # planned | moved | skipped | failed | restored
    message: str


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
    """Each rule: {"rule_name": str, "extensions": [...], "folder": str}. First matching rule wins."""
    source = Path(source)
    compiled = []
    for rule in rules:
        exts, match_all = normalize_extensions(rule.get("extensions", []))
        folder = (rule.get("folder") or "").strip() or rule["rule_name"]
        compiled.append((rule["rule_name"], exts, match_all, source / folder))

    moves: list[PlannedMove] = []
    for file in _top_level_files(source, include_hidden):
        suffix = file.suffix.lower()
        for name, exts, match_all, target in compiled:
            if match_all or suffix in exts:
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
        exists = move.destination.exists()
        if exists and conflict == "skip":
            msg = "destination exists - will be skipped"
        elif exists and conflict == "overwrite":
            msg = "destination exists - will be overwritten"
        elif exists:
            msg = "destination exists - will be renamed"
        else:
            msg = ""
        records.append(MoveRecord(str(move.source), str(move.destination), move.group, "planned", msg))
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


def execute_moves(moves: list[PlannedMove], conflict: str = "rename", ctx: TaskContext | None = None) -> list[MoveRecord]:
    """Move files according to ``moves``. Runs sequentially: moves within one volume are cheap
    renames, and sequential execution keeps conflict resolution race-free."""
    if conflict not in CONFLICT_POLICIES:
        raise ValueError(f"conflict must be one of {CONFLICT_POLICIES}")
    ctx = ctx or TaskContext()
    records: list[MoveRecord] = []
    total = len(moves)
    ctx.progress(0, total)

    for done, move in enumerate(moves, 1):
        if ctx.cancelled:
            ctx.log("Cancelled - remaining files were left in place.")
            break
        src, dst = move.source, move.destination
        try:
            if not src.exists():
                records.append(MoveRecord(str(src), str(dst), move.group, "skipped", "source no longer exists"))
                continue
            move.target_dir.mkdir(parents=True, exist_ok=True)
            message = ""
            if dst.exists():
                if conflict == "skip":
                    records.append(MoveRecord(str(src), str(dst), move.group, "skipped", "destination exists"))
                    continue
                if conflict == "rename":
                    dst = _unique_destination(dst)
                    message = f"renamed to {dst.name}"
                else:
                    message = "overwrote existing file"
                    dst.unlink()
            shutil.move(str(src), str(dst))
            records.append(MoveRecord(str(src), str(dst), move.group, "moved", message))
        except OSError as e:
            records.append(MoveRecord(str(src), str(dst), move.group, "failed", e.strerror or str(e)))
        finally:
            ctx.progress(done, total)

    moved = sum(r.status == "moved" for r in records)
    ctx.log(f"Moved {moved} of {total} file(s).")
    return records


def undo_moves(records: list[MoveRecord], ctx: TaskContext | None = None) -> list[MoveRecord]:
    """Move every successfully moved file back and remove folders that became empty."""
    ctx = ctx or TaskContext()
    to_restore = [r for r in records if r.status == "moved"]
    results: list[MoveRecord] = []
    touched_dirs: dict[Path, Path] = {}  # emptied folder -> organised root (never delete above it)
    ctx.progress(0, len(to_restore))

    for done, rec in enumerate(reversed(to_restore), 1):
        src, dst = Path(rec.source), Path(rec.destination)
        try:
            if not dst.exists():
                results.append(rec._replace(status="failed", message="file is no longer at its new location"))
            elif src.exists():
                results.append(rec._replace(status="failed", message="original location is occupied"))
            else:
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
                touched_dirs[dst.parent] = src.parent
                results.append(rec._replace(status="restored", message=""))
        except OSError as e:
            results.append(rec._replace(status="failed", message=e.strerror or str(e)))
        ctx.progress(done, len(to_restore))

    # remove now-empty folders, deepest first (e.g. 2026/2026-11 then 2026)
    for folder in sorted(touched_dirs, key=lambda p: len(p.parts), reverse=True):
        stop = touched_dirs[folder]
        current = folder
        while current != stop and stop in current.parents:
            try:
                current.rmdir()  # only succeeds when empty
            except OSError:
                break
            current = current.parent

    restored = sum(r.status == "restored" for r in results)
    ctx.log(f"Restored {restored} of {len(to_restore)} file(s).")
    return results
