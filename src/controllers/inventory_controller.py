"""File Inventory controller: runs the scan in the background and fills the tables."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from PySide6.QtCore import QObject, Slot

from src.core.copy_toolkit import format_size
from src.core.inventory import TYPE_FOLDER, InventoryOptions, scan_inventory, split_patterns
from src.core.task_context import TaskContext
from src.views.main_window_view import MainWindow
from src.views.pages.inventory_page import InventoryPage
from src.workers.task_worker import TaskRunner


@dataclass
class InventoryResult:
    files: pd.DataFrame
    summary: pd.DataFrame
    file_count: int
    folder_count: int | None
    total_size: int
    type_count: int
    newest: str


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    """One row per extension: file count, total/average/largest size, share of total size."""
    files = df[df["Type"] != TYPE_FOLDER] if "Type" in df.columns else df
    if files.empty:
        return pd.DataFrame(columns=["Extension", "Files", "Size", "Share %", "Average size", "Largest"])
    ext = files["Extension"].replace("", "(none)")
    grouped = files.groupby(ext, sort=False)["Size"]
    summary = pd.DataFrame({
        "Files": grouped.count().astype("Int64"),
        "Size": grouped.sum().astype("Int64"),
        "Average size": grouped.mean().round().astype("Int64"),
        "Largest": grouped.max().astype("Int64"),
    })
    total = summary["Size"].sum()
    summary.insert(2, "Share %", (summary["Size"] / total * 100).astype(float).round(2) if total else 0.0)
    summary = summary.sort_values("Size", ascending=False).reset_index(names="Extension")
    return summary


def _scan_job(ctx: TaskContext, options: InventoryOptions) -> InventoryResult:
    df = scan_inventory(options, ctx)
    ctx.progress(0, 0)
    files = df[df["Type"] != TYPE_FOLDER] if "Type" in df.columns else df
    newest = files["Modified"].max() if not files.empty else None
    return InventoryResult(
        files=df,
        summary=summarize(df),
        file_count=len(files.index),
        folder_count=int((df["Type"] == TYPE_FOLDER).sum()) if "Type" in df.columns else None,
        total_size=int(files["Size"].sum()) if not files.empty else 0,
        type_count=files["Extension"].nunique() if not files.empty else 0,
        newest=newest.strftime("%Y-%m-%d") if newest is not None and not pd.isna(newest) else "–",
    )


class InventoryController(QObject):
    def __init__(self, window: MainWindow, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.page: InventoryPage = window.inventory_page
        self.runner = TaskRunner(self)

        self.page.scan_requested.connect(self.on_scan)
        self.page.cancel_requested.connect(self.runner.cancel)
        self.runner.busy_changed.connect(self.page.set_busy)
        self.runner.progress.connect(self.page.task_bar.set_progress)
        self.runner.message.connect(self.page.log.append)
        self.runner.succeeded.connect(self._on_succeeded)
        self.runner.failed.connect(self._on_failed)
        self.runner.cancelled.connect(self._on_cancelled)

    @Slot(dict)
    def on_scan(self, cfg: dict) -> None:
        if self.runner.is_running:
            return
        root = cfg["root"]
        if not root or not Path(root).is_dir():
            self.page.mark_folder_invalid()
            self.window.show_warning("Folder not found", "Please choose an existing folder to scan." if not root
                                     else f"The folder does not exist:\n{root}")
            return
        options = InventoryOptions(
            root=root,
            patterns=split_patterns(cfg["patterns"]),
            excludes=split_patterns(cfg["excludes"], default=""),
            recursive=cfg["recursive"],
            include_folders=cfg["include_folders"],
            count_lines=cfg["count_lines"],
            include_hidden=cfg["include_hidden"],
        )
        self.page.task_bar.set_text("Scanning…")
        self.runner.start("scan", _scan_job, options)

    @Slot(str, object)
    def _on_succeeded(self, _name: str, result: object) -> None:
        assert isinstance(result, InventoryResult)
        self.page.files_table.set_dataframe(result.files)
        self.page.summary_table.set_dataframe(result.summary)
        self.page.set_stats(result.file_count, result.folder_count, format_size(result.total_size),
                            result.type_count, result.newest)
        text = f"{result.file_count:,} file(s), {format_size(result.total_size)}"
        self.page.task_bar.finish(f"Scan complete – {text}")
        self.window.show_status(f"Inventory: {text}")
        self.page.tabs.setCurrentIndex(0)

    @Slot(str)
    def _on_cancelled(self, _name: str) -> None:
        self.page.task_bar.finish("Scan cancelled", False)
        self.window.show_status("Scan cancelled")

    @Slot(str, str, str)
    def _on_failed(self, _name: str, message: str, tb: str) -> None:
        self.page.task_bar.finish("Scan failed", False)
        self.page.log.append(tb)
        self.window.show_error("Scan failed", message)

    def shutdown(self) -> bool:
        return self.runner.shutdown()
