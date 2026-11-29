from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import os
from pathlib import Path
from typing import Any, TextIO

import pandas as pd
from PySide6.QtCore import QObject, Signal


class FileWorker(QObject):
    """Worker handling background processing tasks and file metadata extraction."""

    finished = Signal(pd.DataFrame)
    progress = Signal(int)
    error = Signal(str)

    def __init__(self, source_directory: str, recursive_search: bool, file_filter: str):
        super().__init__()
        self.source_directory = source_directory.strip()
        self.recursive_search = recursive_search
        self.file_filter = file_filter.strip()
        self.files: list[Path] = []

    def validate_inputs(self) -> bool:
        """Validates that directory and filter strings are not empty."""
        if not self.source_directory:
            self.error.emit("Source directory field is empty!")
            return False
        # if not self.file_filter:
        #     self.error.emit("File filter field is empty!")
        #     return False
        
        path = Path(self.source_directory).expanduser().resolve()
        if not (path.exists() and path.is_dir()):
            self.error.emit(f"Directory does not exist: {self.source_directory}")
            return False

        return True

    def run(self) -> None:
        """Executes file gathering and multi-threaded processing."""
        try:
            if not self.validate_inputs():
                return

            target_dir = Path(self.source_directory).expanduser().resolve()
            self.files = self.get_files_in_folder(target_dir, self.recursive_search, self.file_filter)

            if not self.files:
                self.finished.emit(pd.DataFrame())
                return

            file_info_data = self.run_with_threading_and_progress(
                self.get_file_info, self.files
            )

            # Filter out empty dicts from failed reads
            valid_records = [rec for rec in file_info_data if rec]
            df = pd.DataFrame(valid_records)
            self.finished.emit(df)

        except Exception as e:
            self.error.emit(str(e))

    def run_with_threading_and_progress(
        self, func: Callable[[Path], dict[str, Any]], items: list[Path], max_workers: int = 0
    ) -> list[dict[str, Any]]:
        """Processes files across thread pool while emitting granular progress updates."""
        if max_workers == 0:
            max_workers = os.cpu_count() or 4

        results = []
        total_items = len(items)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Map futures to track completion order
            future_to_item = {executor.submit(func, item): item for item in items}
            
            for index, future in enumerate(as_completed(future_to_item), 0):
                index += 1
                try:
                    res = future.result()
                    if res:
                        results.append(res)
                except Exception as ex:
                    print(f"An exception of type {type(ex.__name__)} occurred: {ex!s}")

                # Emit progress percentage (0 - 100)
                progress_pct = int((index / total_items) * 100)
                self.progress.emit(progress_pct)

        return results

    def count_lines(self, filepath: Path) -> int:
        """Reads file in binary chunks to count line endings efficiently."""
        def blocks(file: TextIO, size: int = 65536):
            while True:
                b = file.read(size)
                if not b:
                    break
                yield b

        try:
            with open(filepath, "rb") as f:
                return sum(bl.count(b"\n") for bl in blocks(f))
        except Exception:
            return 0

    def epoch_to_timestamp(self, epoch_time: float) -> str:
        """Formats epoch seconds as DD.MM.YYYY - HH:MM:SS."""
        try:
            dt_object = datetime.fromtimestamp(epoch_time)
            return dt_object.strftime("%d.%m.%Y %H:%M:%S")
        except (TypeError, ValueError, OverflowError):
            return "N/A"

    def get_file_info(self, filepath: Path) -> dict[str, Any]:
        """Extracts file stat metadata cross-platform."""
        try:
            stat = filepath.stat()

            # Fix: Linux compatibility fallback for birthtime
            try:
                created_epoch = stat.st_birthtime
            except AttributeError:
                created_epoch = stat.st_mtime  # Fallback to mtime on Linux systems

            return {
                #"Filename": filepath.name,
                "Path": str(filepath),
                "Size (Bytes)": stat.st_size,
                "Lines": self.count_lines(filepath),
                "Created": self.epoch_to_timestamp(created_epoch),
                "Modified": self.epoch_to_timestamp(stat.st_mtime),
            }
        except Exception:
            return {}

    def get_files_in_folder(self, directory: Path, recursive: bool, file_pattern: str) -> list[Path]:
        """Supports comma-separated patterns (e.g. '*.log, *.txt')."""
        if not (directory.is_dir() and directory.exists()):
            return []

        patterns = [p.strip() for p in file_pattern.split(",") if p.strip()]
        if not patterns:
            patterns = ["*.*"]

        matched_files: list[Path] = []
        if not recursive:
            for pattern in patterns:
                matched_files.extend(directory.glob(pattern))
        else:
            for pattern in patterns:
                matched_files.extend(directory.rglob(pattern))

        return list(set(matched_files))