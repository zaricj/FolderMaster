from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
import pandas as pd


class PandasTableModel(QAbstractTableModel):
    """Custom model to wrap a pandas DataFrame for QTableView."""

    def __init__(self, data: pd.DataFrame = None, parent=None):
        super().__init__(parent)
        self._data = data if data is not None else pd.DataFrame()

    def rowCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._data.index)

    def columnCount(self, parent=QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._data.columns)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None

        if role == Qt.ItemDataRole.DisplayRole:
            val = self._data.iloc[index.row(), index.column()]
            if pd.isna(val):
                return ""
            return str(val)

        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if role != Qt.ItemDataRole.DisplayRole:
            return None

        if orientation == Qt.Orientation.Horizontal:
            return str(self._data.columns[section])
        elif orientation == Qt.Orientation.Vertical:
            return str(self._data.index[section])

        return None

    def update_data(self, new_data: pd.DataFrame):
        """Thread-safe update of the internal DataFrame structure."""
        self.beginResetModel()
        self._data = new_data.copy()
        self.endResetModel()