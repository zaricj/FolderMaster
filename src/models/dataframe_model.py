"""
QAbstractTableModel over a pandas DataFrame (evolved from tools/fileinventory/models/pandas_model.py).

* Sorting and filtering are done with pandas on the whole frame (fast for 100k+ rows) instead of
  QSortFilterProxyModel, whose per-cell ``lessThan`` calls are slow for large data.
* Cell values are read from cached numpy arrays (``DataFrame.iloc`` per cell is slow).
* Typed presentation: thousands separators, human-readable byte sizes, ISO timestamps,
  right-aligned numbers, coloured status cells, full value in the tooltip.

Thread-safety: the model must only be touched from the GUI thread. Worker threads hand a
finished DataFrame over via a queued signal, then ``set_dataframe`` swaps it in.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QColor

from src.core.copy_toolkit import format_size

ModelIndex = QModelIndex | QPersistentModelIndex

# Status words used by the organizer / copy results -> tone
STATUS_TONES: dict[str, str] = {
    "moved": "success",
    "copied": "success",
    "restored": "success",
    "planned": "info",
    "skipped": "warning",
    "duplicate": "warning",
    "cancelled": "neutral",
    "failed": "error",
    "missing": "error",
}
# tone -> (foreground, background), per theme
TONE_COLORS: dict[str, dict[str, tuple[str, str]]] = {
    "light": {
        "success": ("#0B6B3A", "#E3F5EA"),
        "info": ("#174EA6", "#E6EEFB"),
        "warning": ("#6B5900", "#FFF6D6"),
        "neutral": ("#5F6368", "#EEF0F3"),
        "error": ("#A50E0E", "#FCE8E8"),
    },
    "dark": {
        "success": ("#6FD49A", "#15352A"),
        "info": ("#8AB4FF", "#1A2C4D"),
        "warning": ("#E8C964", "#3A3014"),
        "neutral": ("#A9B1BD", "#2A2F38"),
        "error": ("#FF8F8F", "#3D1C20"),
    },
}
_status_colors: dict[str, tuple[QColor, QColor]] = {}


def set_status_theme(theme: str) -> None:
    """Selects the status cell colours for "light" or "dark". Views must repaint afterwards."""
    tones = TONE_COLORS.get(theme, TONE_COLORS["light"])
    _status_colors.clear()
    for status, tone in STATUS_TONES.items():
        fg, bg = tones[tone]
        _status_colors[status] = (QColor(fg), QColor(bg))


set_status_theme("light")
SIZE_COLUMNS = {"Size", "Size (Bytes)", "Average size", "Largest"}
STATUS_COLUMN = "Status"


class DataFrameModel(QAbstractTableModel):
    """Read-only table model with pandas-backed sort and filter."""

    shown_rows_changed = Signal(int, int)  # visible rows, total rows

    def __init__(self, data: pd.DataFrame | None = None, parent=None) -> None:
        super().__init__(parent)
        self._source = pd.DataFrame()
        self._view = pd.DataFrame()
        self._values: np.ndarray = np.empty((0, 0), dtype=object)
        self._kinds: list[str] = []
        self._filter_text = ""
        self._sort: tuple[int, Qt.SortOrder] | None = None
        self.human_sizes = True
        if data is not None:
            self.set_dataframe(data)

    # -- public API -----------------------------------------------------------------
    def set_dataframe(self, data: pd.DataFrame) -> None:
        self.beginResetModel()
        self._source = data.reset_index(drop=True)
        self._search_blob: pd.Series | None = None  # built lazily on first filter
        self._sort = None
        self._rebuild_view()
        self.endResetModel()
        self._emit_counts()

    def clear(self) -> None:
        self.set_dataframe(pd.DataFrame())

    def source_dataframe(self) -> pd.DataFrame:
        """All rows, unfiltered."""
        return self._source

    def visible_dataframe(self) -> pd.DataFrame:
        """Rows as currently shown (filter + sort applied)."""
        return self._view

    def set_filter_text(self, text: str) -> None:
        text = text.strip().lower()
        if text == self._filter_text:
            return
        self.beginResetModel()
        self._filter_text = text
        self._rebuild_view()
        self.endResetModel()
        self._emit_counts()

    def set_human_sizes(self, enabled: bool) -> None:
        self.human_sizes = enabled
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1))

    # -- Qt model interface ---------------------------------------------------------
    def rowCount(self, parent: ModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._view.index)

    def columnCount(self, parent: ModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._view.columns)

    def data(self, index: ModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        value = self._values[row, col]

        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(value, col)
        if role == Qt.ItemDataRole.ToolTipRole:
            if self._kinds[col] == "size" and not _is_na(value):
                return f"{int(value):,} bytes"
            text = self._display(value, col)
            return text if len(text) > 40 else None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if self._kinds[col] in ("int", "float", "size"):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if role in (Qt.ItemDataRole.ForegroundRole, Qt.ItemDataRole.BackgroundRole) and self._kinds[col] == "status":
            colors = _status_colors.get(str(value).lower())
            if colors:
                return colors[0] if role == Qt.ItemDataRole.ForegroundRole else colors[1]
        if role == Qt.ItemDataRole.UserRole:
            return value
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self._view.columns[section]) if section < len(self._view.columns) else None
        return str(section + 1)

    def flags(self, index: ModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        if column < 0 or column >= len(self._source.columns):
            return
        self.layoutAboutToBeChanged.emit()
        self._sort = (column, order)
        self._rebuild_view()
        self.layoutChanged.emit()

    # -- internals ------------------------------------------------------------------
    def _rebuild_view(self) -> None:
        view = self._source
        if self._filter_text and not view.empty:
            if self._search_blob is None:  # one lower-cased text line per row, built once per data set
                values = view.to_numpy(dtype=object)
                self._search_blob = pd.Series(
                    [" ".join(str(v) for v in row if not _is_na(v)).lower() for row in values],
                    index=view.index,
                )
            mask = self._search_blob.str.contains(self._filter_text, regex=False)
            view = view[mask]
        if self._sort is not None and not view.empty:
            column, order = self._sort
            name = view.columns[column]
            series = view[name]
            key = (lambda s: s.str.lower()) if series.dtype == object or pd.api.types.is_string_dtype(series.dtype) else None
            try:
                view = view.sort_values(by=name, ascending=order == Qt.SortOrder.AscendingOrder,
                                        na_position="last", kind="stable", key=key)
            except TypeError:  # mixed types: fall back to string ordering
                view = view.sort_values(by=name, ascending=order == Qt.SortOrder.AscendingOrder,
                                        key=lambda s: s.astype(str).str.lower(), kind="stable")
        self._view = view
        self._values = view.to_numpy(dtype=object) if not view.empty else np.empty((0, len(view.columns)), dtype=object)
        self._kinds = [self._column_kind(name, view[name].dtype) for name in view.columns]

    @staticmethod
    def _column_kind(name: str, dtype) -> str:
        if name == STATUS_COLUMN:
            return "status"
        if name in SIZE_COLUMNS:
            return "size"
        if pd.api.types.is_bool_dtype(dtype):
            return "bool"
        if pd.api.types.is_integer_dtype(dtype):
            return "int"
        if pd.api.types.is_float_dtype(dtype):
            return "float"
        if pd.api.types.is_datetime64_any_dtype(dtype):
            return "datetime"
        return "text"

    def _display(self, value, col: int) -> str:
        if _is_na(value):
            return ""
        kind = self._kinds[col]
        if kind == "size":
            return format_size(int(value)) if self.human_sizes else f"{int(value):,}"
        if kind == "int":
            return f"{int(value):,}"
        if kind == "float":
            return f"{value:,.2f}"
        if kind == "datetime":
            return pd.Timestamp(value).strftime("%Y-%m-%d %H:%M:%S")
        return str(value)

    def _emit_counts(self) -> None:
        self.shown_rows_changed.emit(len(self._view.index), len(self._source.index))


def _is_na(value) -> bool:
    try:
        return value is None or bool(pd.isna(value))
    except (TypeError, ValueError):
        return False
