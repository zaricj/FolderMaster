"""Composition root for the controllers; owns application-wide concerns (close/shutdown)."""
from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QMessageBox

from src.controllers.copy_controller import CopyController
from src.controllers.export_controller import ExportController
from src.controllers.inventory_controller import InventoryController
from src.controllers.organizer_controller import OrganizerController
from src.models.organizer_model import OrganizerModel
from src.views.main_window_view import MainWindow


class MainController(QObject):
    def __init__(self, view: MainWindow, model: OrganizerModel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self.organizer = OrganizerController(view, model, self)
        self.copy = CopyController(view, self)
        self.inventory = InventoryController(view, self)
        self.exporter = ExportController(view, self)
        for panel in (
            view.organizer_page.results_table,
            view.copy_page.results_table,
            view.inventory_page.files_table,
            view.inventory_page.summary_table,
        ):
            self.exporter.attach(panel)
        view.set_close_guard(self._can_close)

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
        for runner in self._runners():
            runner.shutdown()
        return True
