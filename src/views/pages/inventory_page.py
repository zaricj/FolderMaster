"""File Inventory page - scan folders and show files/folders in a sortable, exportable table."""
from __future__ import annotations

from PySide6.QtCore import QSettings, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.views.widgets.common import (
    Card,
    LogPanel,
    PathField,
    PathMode,
    StatTile,
    TaskBar,
    field_label,
    make_button,
    set_invalid,
)
from src.views.widgets.data_table import DataTablePanel


class InventoryPage(QWidget):
    TITLE = "File Inventory"
    SUBTITLE = "List directories and files with size, line count and timestamps – then export to CSV or Excel."

    scan_requested = Signal(dict)
    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.scan_button.clicked.connect(lambda: self.scan_requested.emit(self.collect_config()))
        self.folder.line_edit.returnPressed.connect(self.scan_button.click)
        self.task_bar.cancel_clicked.connect(self.cancel_requested)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # -- scan settings ------------------------------------------------------------------
        card = Card("Scan")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.folder = PathField(PathMode.FOLDER, "Folder or network share to scan…")
        self.patterns_edit = QLineEdit()
        self.patterns_edit.setPlaceholderText("*  (e.g. *.log, *.xml)")
        self.patterns_edit.setToolTip("Comma-separated file name patterns (case-insensitive)")
        self.excludes_edit = QLineEdit()
        self.excludes_edit.setPlaceholderText("e.g. .git, node_modules, *.tmp")
        self.excludes_edit.setToolTip("Files or folders matching these patterns are skipped entirely")
        grid.addWidget(field_label("Folder"), 0, 0)
        grid.addWidget(self.folder, 0, 1, 1, 3)
        grid.addWidget(field_label("Include"), 1, 0)
        grid.addWidget(self.patterns_edit, 1, 1)
        grid.addWidget(field_label("Exclude"), 1, 2)
        grid.addWidget(self.excludes_edit, 1, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        card.body.addLayout(grid)

        options = QHBoxLayout()
        options.setSpacing(18)
        self.recursive_check = QCheckBox("Include sub-folders")
        self.recursive_check.setChecked(True)
        self.folders_check = QCheckBox("List folders too")
        self.folders_check.setToolTip("Adds a row per folder with its total size and file count")
        self.lines_check = QCheckBox("Count lines (slower)")
        self.lines_check.setToolTip("Reads every matching file - can take a while on large or remote folders")
        self.hidden_check = QCheckBox("Include hidden items")
        self.hidden_check.setChecked(True)
        for widget in (self.recursive_check, self.folders_check, self.lines_check, self.hidden_check):
            options.addWidget(widget)
        options.addStretch(1)
        self.scan_button = make_button("Scan folder", "primary")
        self.scan_button.setMinimumWidth(130)
        options.addWidget(self.scan_button)
        card.body.addLayout(options)
        root.addWidget(card)

        # -- results ------------------------------------------------------------------------
        results = Card("Results")
        self.task_bar = TaskBar()
        results.body.addWidget(self.task_bar)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.stat_files = StatTile("Files")
        self.stat_folders = StatTile("Folders")
        self.stat_size = StatTile("Total size")
        self.stat_types = StatTile("File types")
        self.stat_newest = StatTile("Last modified")
        for tile in (self.stat_files, self.stat_folders, self.stat_size, self.stat_types, self.stat_newest):
            stats.addWidget(tile)
        results.body.addLayout(stats)

        self.tabs = QTabWidget()
        self.files_table = DataTablePanel(export_basename="file_inventory")
        self.summary_table = DataTablePanel(export_basename="file_inventory_summary")
        self.log = LogPanel()
        for widget, title in ((self.files_table, "Files"), (self.summary_table, "Summary by type"), (self.log, "Log")):
            wrap = QWidget()
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(10, 10, 10, 10)
            lay.addWidget(widget)
            self.tabs.addTab(wrap, title)
        results.body.addWidget(self.tabs, 1)
        root.addWidget(results, 1)

    # -- state ------------------------------------------------------------------------------
    def collect_config(self) -> dict:
        return {
            "root": self.folder.text(),
            "patterns": self.patterns_edit.text(),
            "excludes": self.excludes_edit.text(),
            "recursive": self.recursive_check.isChecked(),
            "include_folders": self.folders_check.isChecked(),
            "count_lines": self.lines_check.isChecked(),
            "include_hidden": self.hidden_check.isChecked(),
        }

    def mark_folder_invalid(self) -> None:
        set_invalid(self.folder.line_edit, True)
        self.folder.line_edit.setFocus()

    @Slot(bool)
    def set_busy(self, busy: bool) -> None:
        for widget in (self.scan_button, self.folder, self.patterns_edit, self.excludes_edit,
                       self.recursive_check, self.folders_check, self.lines_check, self.hidden_check):
            widget.setEnabled(not busy)
        self.files_table.set_export_enabled(not busy)
        self.summary_table.set_export_enabled(not busy)
        self.task_bar.set_busy(busy)

    def set_stats(self, files: int, folders: int | None, size: str, types: int, newest: str) -> None:
        self.stat_files.set_value(f"{files:,}")
        self.stat_folders.set_value("–" if folders is None else f"{folders:,}")
        self.stat_size.set_value(size)
        self.stat_types.set_value(f"{types:,}")
        self.stat_newest.set_value(newest)

    # -- settings ---------------------------------------------------------------------------
    def save_settings(self, settings: QSettings) -> None:
        settings.beginGroup("inventory")
        settings.setValue("folder", self.folder.text())
        settings.setValue("patterns", self.patterns_edit.text())
        settings.setValue("excludes", self.excludes_edit.text())
        settings.setValue("recursive", self.recursive_check.isChecked())
        settings.setValue("folders", self.folders_check.isChecked())
        settings.setValue("lines", self.lines_check.isChecked())
        settings.setValue("hidden", self.hidden_check.isChecked())
        settings.endGroup()

    def restore_settings(self, settings: QSettings) -> None:
        settings.beginGroup("inventory")
        self.folder.set_text(str(settings.value("folder", "")))
        self.patterns_edit.setText(str(settings.value("patterns", "")))
        self.excludes_edit.setText(str(settings.value("excludes", "")))
        self.recursive_check.setChecked(settings.value("recursive", True, type=bool))
        self.folders_check.setChecked(settings.value("folders", False, type=bool))
        self.lines_check.setChecked(settings.value("lines", False, type=bool))
        self.hidden_check.setChecked(settings.value("hidden", True, type=bool))
        settings.endGroup()
