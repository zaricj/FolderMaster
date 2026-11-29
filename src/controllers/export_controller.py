"""Runs table exports (CSV / Excel) on a background thread for any DataTablePanel."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from src.core.exporter import export_to_csv, export_to_excel
from src.core.task_context import TaskContext
from src.views.main_window_view import MainWindow
from src.views.widgets.data_table import DataTablePanel
from src.workers.task_worker import TaskRunner


def _export_job(ctx: TaskContext, df, path: str, fmt: str) -> str:
    ctx.progress(0, 0)
    if fmt == "excel":
        return export_to_excel(df, path)
    return export_to_csv(df, path, delimiter=";" if fmt == "csv_semicolon" else ",")


class ExportController(QObject):
    def __init__(self, window: MainWindow, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.runner = TaskRunner(self)
        self._panels: list[DataTablePanel] = []
        self.runner.succeeded.connect(self._on_succeeded)
        self.runner.failed.connect(self._on_failed)
        self.runner.busy_changed.connect(self._on_busy_changed)

    def attach(self, panel: DataTablePanel) -> None:
        self._panels.append(panel)
        panel.export_requested.connect(lambda fmt, path, p=panel: self.export(p, fmt, path))

    def export(self, panel: DataTablePanel, fmt: str, path: str) -> None:
        if self.runner.is_running:
            self.window.show_warning("Export in progress", "Please wait until the current export has finished.")
            return
        # Hand the worker its own copy: the GUI may re-sort/replace the model's frame meanwhile.
        df = panel.model.visible_dataframe().copy()
        if df.empty:
            self.window.show_warning("Nothing to export", "The table is empty.")
            return
        self.window.show_status(f"Exporting {len(df):,} rows to {Path(path).name}…")
        self.runner.start("export", _export_job, df, path, fmt)

    def shutdown(self) -> bool:
        return self.runner.shutdown()

    @Slot(str, object)
    def _on_succeeded(self, _name: str, output_path: object) -> None:
        path = str(output_path)
        self.window.show_status(f"Export completed: {path}")
        if self.window.confirm("Export completed", f"The table was exported to:\n{path}", "Open folder", "Close",
                               QMessageBox.Icon.Information):
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    @Slot(str, str, str)
    def _on_failed(self, _name: str, message: str, _tb: str) -> None:
        self.window.show_status("Export failed")
        hint = "\n\nIs the file open in Excel?" if "Permission" in message else ""
        self.window.show_error("Export failed", message + hint)

    @Slot(bool)
    def _on_busy_changed(self, busy: bool) -> None:
        for panel in self._panels:
            panel.export_button.setEnabled(not busy and panel.model.rowCount() > 0)
