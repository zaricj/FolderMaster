"""Composition root for the controllers; owns application-wide concerns (close/shutdown)."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QMessageBox

from src.controllers.copy_controller import CopyController
from src.controllers.export_controller import ExportController
from src.controllers.inventory_controller import InventoryController
from src.controllers.organizer_controller import OrganizerController
from src.models.dataframe_model import set_status_theme
from src.models.organizer_model import OrganizerModel
from src.views.main_window_view import MainWindow
from src.views.theme import ThemeManager


class MainController(QObject):
    SHUTDOWN_TIMEOUT_S = 30  # total time to wait for all background tasks when closing

    def __init__(self, view: MainWindow, model: OrganizerModel, theme: ThemeManager,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self.theme = theme
        self.organizer = OrganizerController(view, model, self)
        self.copy = CopyController(view, self)
        self.inventory = InventoryController(view, self)
        self.exporter = ExportController(view, self)
        self.tables = (
            view.organizer_page.results_table,
            view.copy_page.results_table,
            view.inventory_page.files_table,
            view.inventory_page.summary_table,
        )
        for panel in self.tables:
            self.exporter.attach(panel)
        view.set_close_guard(self._can_close)

        # appearance
        set_status_theme(theme.effective)
        view.set_theme_mode(theme.mode)
        view.theme_mode_requested.connect(theme.set_mode)
        view.theme_toggle_requested.connect(theme.toggle)
        theme.theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, effective: str) -> None:
        set_status_theme(effective)
        self.view.set_theme_mode(self.theme.mode)
        for panel in self.tables:
            panel.table.viewport().update()

    def _runners(self):
        return [c.runner for c in (self.organizer, self.copy, self.inventory, self.exporter)]

    def _can_close(self) -> bool:
        running = [r.task_name for r in self._runners() if r.is_running]
        if running and not self.view.confirm(
            "Operation in progress",
            f"Still running: {', '.join(running)}.\n\nCancel and exit? Files currently being copied are finished first.",
            "Cancel and exit", "Keep running", QMessageBox.Icon.Warning,
        ):
            return False
        self.view.show_status("Stopping background tasks…")
        QApplication.processEvents()
        runners = self._runners()
        for runner in runners:  # cancel everything first so all tasks wind down in parallel
            runner.cancel()
        deadline = time.monotonic() + self.SHUTDOWN_TIMEOUT_S
        still_running = [
            r.task_name for r in runners
            if not r.shutdown(max(0, int((deadline - time.monotonic()) * 1000)))
        ]
        if still_running:
            # Closing now would destroy a QThread that is still running and crash the app.
            self.view.show_status("Waiting for background tasks to stop…")
            self.view.show_warning(
                "Still stopping",
                f"Still finishing: {', '.join(still_running)}.\n\nA large file may still be in transfer. "
                "The task has been cancelled - please close the window again in a moment.",
            )
            return False
        # The undo log only lives in memory: once the app closes the last run can't be undone,
        # so the backups of files it overwrote are no longer needed.
        self.organizer.model.clear_undo_log()
        return True
