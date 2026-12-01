"""Table panel: search box, row counter, export menu and a sortable QTableView."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QModelIndex, QPoint, QProcess, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from src.models.dataframe_model import DataFrameModel
from src.views.widgets.common import make_button

PATH_COLUMNS = ("Path", "Destination", "Source")

EXPORT_FORMATS = {
    "excel": ("Excel workbook (*.xlsx)", ".xlsx"),
    "csv_semicolon": ("CSV – semicolon separated (*.csv)", ".csv"),
    "csv_comma": ("CSV – comma separated (*.csv)", ".csv"),
}


class DataTablePanel(QWidget):
    """Presentation of a DataFrameModel. Export itself is executed by a controller."""

    export_requested = Signal(str, str)  # format key, target path

    def __init__(self, export_basename: str = "export", show_size_toggle: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.export_basename = export_basename
        self.last_export_dir = ""
        self.model = DataFrameModel(parent=self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # toolbar --------------------------------------------------------------------
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search in all columns…")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(360)
        self.count_label = QLabel("No data")
        self.count_label.setObjectName("hint")
        self.size_toggle = QCheckBox("Readable sizes")
        self.size_toggle.setChecked(True)
        self.size_toggle.setToolTip("Show sizes as KB/MB/GB instead of bytes (exports always contain bytes)")
        self.size_toggle.setVisible(show_size_toggle)
        self.export_button = make_button("Export", "primary", "Export the rows currently shown (search and sort applied)")
        self.export_button.setEnabled(False)
        export_menu = QMenu(self.export_button)
        for key, (label, _ext) in EXPORT_FORMATS.items():
            action = export_menu.addAction(label)
            action.triggered.connect(lambda _checked=False, k=key: self._choose_export_path(k))
        self.export_button.setMenu(export_menu)
        self.export_button.setProperty("hasMenu", True)

        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.count_label)
        toolbar.addStretch(1)
        toolbar.addWidget(self.size_toggle)
        toolbar.addWidget(self.export_button)
        layout.addLayout(toolbar)

        # table ----------------------------------------------------------------------
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        header.setHighlightSections(False)
        header.setSortIndicatorShown(True)
        layout.addWidget(self.table, 1)

        copy_action = QAction("Copy", self.table)
        copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        copy_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        copy_action.triggered.connect(self.copy_selection)
        self.table.addAction(copy_action)

        # debounce search so typing in a 100k-row table stays smooth
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(lambda: self.model.set_filter_text(self.search.text()))

        self.search.textChanged.connect(self._search_timer.start)
        self.size_toggle.toggled.connect(self.model.set_human_sizes)
        self.model.shown_rows_changed.connect(self._update_count)
        self.model.modelReset.connect(self._on_model_reset)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.doubleClicked.connect(self._open_index)

    # -- public slots -------------------------------------------------------------------
    @Slot(object)
    def set_dataframe(self, df) -> None:
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.model.set_dataframe(df)
        self._autosize_columns()

    @Slot()
    def clear(self) -> None:
        self.model.clear()

    def set_export_enabled(self, enabled: bool) -> None:
        self.export_button.setEnabled(enabled and self.model.rowCount() > 0)

    # -- internals ----------------------------------------------------------------------
    @Slot(int, int)
    def _update_count(self, shown: int, total: int) -> None:
        if total == 0:
            self.count_label.setText("No data")
        elif shown == total:
            self.count_label.setText(f"{total:,} rows")
        else:
            self.count_label.setText(f"{shown:,} of {total:,} rows")
        self.export_button.setEnabled(shown > 0)

    @Slot()
    def _on_model_reset(self) -> None:
        self.export_button.setEnabled(self.model.rowCount() > 0)

    def _autosize_columns(self) -> None:
        header = self.table.horizontalHeader()
        metrics = self.table.fontMetrics()
        sample = min(self.model.rowCount(), 200)
        for col in range(self.model.columnCount()):
            title = str(self.model.headerData(col, Qt.Orientation.Horizontal))
            width = metrics.horizontalAdvance(title) + 36
            for row in range(sample):
                text = self.model.data(self.model.index(row, col)) or ""
                width = max(width, metrics.horizontalAdvance(text) + 24)
            header.resizeSection(col, min(width, 520))

    @Slot(str)
    def _choose_export_path(self, fmt: str) -> None:
        label, ext = EXPORT_FORMATS[fmt]
        start = os.path.join(self.last_export_dir, self.export_basename + ext) if self.last_export_dir else self.export_basename + ext
        path, _ = QFileDialog.getSaveFileName(self, "Export table", start, label)
        if not path:
            return
        if not path.lower().endswith(ext):
            path += ext
        self.last_export_dir = str(Path(path).parent)
        self.export_requested.emit(fmt, path)

    @Slot()
    def copy_selection(self) -> None:
        """Copy selected rows as tab-separated text (pastes cleanly into Excel)."""
        rows = sorted({idx.row() for idx in self.table.selectionModel().selectedIndexes()})
        if not rows:
            return
        cols = range(self.model.columnCount())
        header = "\t".join(str(self.model.headerData(c, Qt.Orientation.Horizontal)) for c in cols)
        lines = [header] + [
            "\t".join(self.model.data(self.model.index(r, c)) or "" for c in cols) for r in rows
        ]
        QGuiApplication.clipboard().setText("\n".join(lines))

    def _path_for_row(self, row: int) -> str | None:
        df = self.model.visible_dataframe()
        for name in PATH_COLUMNS:
            if name in df.columns:
                value = df.iloc[row][name]
                if isinstance(value, str) and value and os.path.exists(value):
                    return value
        return None

    @Slot(QPoint)
    def _show_context_menu(self, pos: QPoint) -> None:
        index = self.table.indexAt(pos)
        menu = QMenu(self)
        copy_action = menu.addAction("Copy selected rows")
        copy_action.setEnabled(self.table.selectionModel().hasSelection())
        path = self._path_for_row(index.row()) if index.isValid() else None
        menu.addSeparator()
        open_action = menu.addAction("Open")
        reveal_action = menu.addAction("Show in Explorer" if sys.platform == "win32" else "Open containing folder")
        copy_path_action = menu.addAction("Copy path")
        for action in (open_action, reveal_action, copy_path_action):
            action.setEnabled(path is not None)

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is copy_action:
            self.copy_selection()
        elif chosen is open_action and path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif chosen is reveal_action and path:
            reveal_in_file_manager(path)
        elif chosen is copy_path_action and path:
            QGuiApplication.clipboard().setText(path)

    @Slot(QModelIndex)
    def _open_index(self, index: QModelIndex) -> None:
        path = self._path_for_row(index.row())
        if path:
            reveal_in_file_manager(path)


def reveal_in_file_manager(path: str) -> None:
    if sys.platform == "win32":
        QProcess.startDetached("explorer.exe", [f"/select,{os.path.normpath(path)}"])
    else:
        target = path if os.path.isdir(path) else os.path.dirname(path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))
