"""Small reusable presentation widgets. No business logic lives here."""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from PySide6.QtCore import QSignalBlocker, Qt, Signal, Slot
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def make_button(text: str, variant: str = "", tooltip: str = "", parent: QWidget | None = None) -> QPushButton:
    """QPushButton styled through the QSS ``variant`` property (primary / danger / ghost)."""
    button = QPushButton(text, parent)
    if variant:
        button.setProperty("variant", variant)
    if tooltip:
        button.setToolTip(tooltip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def field_label(text: str, parent: QWidget | None = None) -> QLabel:
    label = QLabel(text, parent)
    label.setObjectName("fieldLabel")
    return label


def hint_label(text: str, parent: QWidget | None = None) -> QLabel:
    label = QLabel(text, parent)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


def set_invalid(widget: QWidget, invalid: bool) -> None:
    """Toggle the red 'invalid' outline defined in the stylesheet."""
    widget.setProperty("invalid", invalid)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class Card(QFrame):
    """White rounded panel with an optional title/subtitle header."""

    def __init__(self, title: str = "", subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 18)
        outer.setSpacing(12)

        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        if title or subtitle:
            titles = QVBoxLayout()
            titles.setSpacing(2)
            if title:
                self.title_label = QLabel(title)
                self.title_label.setObjectName("cardTitle")
                titles.addWidget(self.title_label)
            if subtitle:
                sub = QLabel(subtitle)
                sub.setObjectName("cardSubtitle")
                sub.setWordWrap(True)
                titles.addWidget(sub)
            self.header.addLayout(titles, 1)
            outer.addLayout(self.header)

        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)

    def add_header_widget(self, widget: QWidget) -> None:
        self.header.addWidget(widget, 0, Qt.AlignmentFlag.AlignTop)


class PathMode(Enum):
    FOLDER = "folder"
    OPEN_FILE = "open"
    SAVE_FILE = "save"


class PathField(QWidget):
    """Line edit + browse button for folders or files. Emits ``path_changed`` on edits/browse."""

    path_changed = Signal(str)

    def __init__(
        self,
        mode: PathMode = PathMode.FOLDER,
        placeholder: str = "",
        file_filter: str = "All files (*)",
        dialog_title: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.mode, self.file_filter = mode, file_filter
        self.dialog_title = dialog_title or {"folder": "Select folder", "open": "Select file", "save": "Save as"}[mode.value]

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.line_edit = QLineEdit()
        self.line_edit.setPlaceholderText(placeholder)
        self.line_edit.setClearButtonEnabled(True)
        self.button = make_button("Browse…")
        self.button.setToolTip(self.dialog_title)
        layout.addWidget(self.line_edit, 1)
        layout.addWidget(self.button)

        self.button.clicked.connect(self._browse)
        self.line_edit.textChanged.connect(self._on_text_changed)

    def text(self) -> str:
        return self.line_edit.text().strip().strip('"')

    def set_text(self, text: str) -> None:
        self.line_edit.setText(text)
        self.line_edit.setCursorPosition(0)

    @Slot()
    def _browse(self) -> None:
        start = self.text()
        if self.mode is PathMode.FOLDER:
            path = QFileDialog.getExistingDirectory(self, self.dialog_title, start)
        elif self.mode is PathMode.OPEN_FILE:
            path, _ = QFileDialog.getOpenFileName(self, self.dialog_title, start, self.file_filter)
        else:
            path, _ = QFileDialog.getSaveFileName(self, self.dialog_title, start, self.file_filter)
        if path:
            self.set_text(path)

    @Slot(str)
    def _on_text_changed(self, _text: str) -> None:
        set_invalid(self.line_edit, False)
        self.path_changed.emit(self.text())


class SegmentedControl(QWidget):
    """Exclusive row of toggle buttons (a modern replacement for radio buttons)."""

    current_changed = Signal(str)  # key

    def __init__(self, options: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._keys: list[str] = []
        for i, (key, label) in enumerate(options):
            btn = QPushButton(label)
            btn.setObjectName("segment")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if i == 0:
                btn.setProperty("position", "first")
            if i == len(options) - 1:
                btn.setProperty("position", "last")
            self._group.addButton(btn, i)
            self._keys.append(key)
            layout.addWidget(btn)
        layout.addStretch(1)
        self._group.button(0).setChecked(True)
        self._group.idClicked.connect(lambda i: self.current_changed.emit(self._keys[i]))

    def current_key(self) -> str:
        return self._keys[max(0, self._group.checkedId())]

    def set_current_key(self, key: str) -> None:
        if key in self._keys:
            self._group.button(self._keys.index(key)).setChecked(True)
            self.current_changed.emit(key)


class StatTile(QFrame):
    """Compact KPI tile: big number + caption."""

    def __init__(self, caption: str, value: str = "–", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(0)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("statValue")
        caption_label = QLabel(caption)
        caption_label.setObjectName("statLabel")
        layout.addWidget(self.value_label)
        layout.addWidget(caption_label)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: str, tone: str = "") -> None:
        """tone: "" (accent), "success" or "danger" - styled in the QSS."""
        self.value_label.setText(value)
        if self.value_label.property("tone") != tone:
            self.value_label.setProperty("tone", tone)
            self.value_label.style().unpolish(self.value_label)
            self.value_label.style().polish(self.value_label)


class TaskBar(QFrame):
    """Progress strip with status text and a Cancel button, driven by a TaskRunner."""

    cancel_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("taskBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(12)
        self.label = QLabel("Ready")
        self.label.setObjectName("taskText")
        self.label.setMinimumWidth(180)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.percent = QLabel("")
        self.percent.setObjectName("taskText")
        self.percent.setMinimumWidth(110)
        self.percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.cancel_button = make_button("Cancel", "danger")
        self.cancel_button.setEnabled(False)
        layout.addWidget(self.label)
        layout.addWidget(self.bar, 1)
        layout.addWidget(self.percent)
        layout.addWidget(self.cancel_button)
        self.cancel_button.clicked.connect(self._on_cancel)
        self.reset()

    @Slot()
    def _on_cancel(self) -> None:
        self.cancel_button.setEnabled(False)
        self.label.setText("Cancelling…")
        self.cancel_clicked.emit()

    @Slot()
    def reset(self) -> None:
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.percent.setText("")

    @Slot(bool)
    def set_busy(self, busy: bool) -> None:
        self.cancel_button.setEnabled(busy)
        if busy:
            self.bar.setRange(0, 0)  # indeterminate until the first progress report
            self.percent.setText("")

    @Slot(str)
    def set_text(self, text: str) -> None:
        self.label.setText(text)

    @Slot(int, int)
    def set_progress(self, done: int, total: int) -> None:
        if total <= 0:
            self.bar.setRange(0, 0)
            self.percent.setText(f"{done:,} items" if done else "")
            return
        self.bar.setRange(0, total)
        self.bar.setValue(min(done, total))
        self.percent.setText(f"{done:,} / {total:,}")

    def finish(self, text: str, success: bool = True) -> None:
        self.cancel_button.setEnabled(False)
        self.bar.setRange(0, 1)
        self.bar.setValue(1 if success else 0)
        self.label.setText(text)


class LogPanel(QWidget):
    """Read-only, timestamped, size-capped log view with a Clear button."""

    def __init__(self, title: str = "Activity log", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        header = QHBoxLayout()
        label = field_label(title)
        self.clear_button = QToolButton()
        self.clear_button.setText("Clear")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        header.addWidget(label)
        header.addStretch(1)
        header.addWidget(self.clear_button)
        layout.addLayout(header)

        self.view = QPlainTextEdit()
        self.view.setObjectName("logView")
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(5000)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.view.setFont(mono)
        layout.addWidget(self.view, 1)
        self.clear_button.clicked.connect(self.view.clear)

    @Slot(str)
    def append(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        for line in message.strip("\n").splitlines() or [""]:
            self.view.appendPlainText(f"[{stamp}]  {line}")
        self.view.moveCursor(QTextCursor.MoveOperation.End)

    def set_text(self, message: str) -> None:
        with QSignalBlocker(self.view):
            self.view.clear()
        self.append(message)
