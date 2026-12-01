"""
MainWindow - application shell (presentation only).

Layout:  [ sidebar navigation | page header + stacked pages ]  + status bar

Rules (unchanged from the original design):
    - No business logic; no imports from models/ or controllers/.
    - User interactions become Signals; the controllers drive updates through public slots.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSettings, Qt, Signal, Slot
from PySide6.QtGui import QCloseEvent, QColor, QGuiApplication, QIcon, QKeySequence, QPainter, QPixmap, QShortcut, QShowEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from src.views.pages.copy_page import CopyPage
from src.views.pages.inventory_page import InventoryPage
from src.views.pages.organizer_page import OrganizerPage


def build_app_icon() -> QIcon:
    """Draws the application icon (folder glyph on the accent colour) at several sizes."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#0B5CD5"))
        p.drawRoundedRect(0, 0, size, size, size * 0.22, size * 0.22)
        p.setBrush(QColor("#FFFFFF"))
        m = size * 0.2
        w, h = size - 2 * m, size * 0.48
        top = size * 0.30
        p.drawRoundedRect(int(m), int(top - size * 0.07), int(w * 0.45), int(size * 0.14), size * 0.04, size * 0.04)
        p.drawRoundedRect(int(m), int(top), int(w), int(h), size * 0.06, size * 0.06)
        p.end()
        icon.addPixmap(pm)
    return icon


THEME_OPTIONS = (
    ("light", "Light", "Light theme"),
    ("dark", "Dark", "Dark theme"),
    ("system", "Auto", "Follow the operating system's light/dark setting"),
)


class MainWindow(QMainWindow):
    page_changed = Signal(int)
    theme_mode_requested = Signal(str)  # "light" / "dark" / "system"
    theme_toggle_requested = Signal()

    def __init__(self, app_name: str, org_name: str, version: str = "", default_workers: int = 8) -> None:
        super().__init__()
        self.settings = QSettings(org_name, app_name)
        self._close_guard: Callable[[], bool] | None = None
        self._state_restored = False

        self.setWindowTitle(app_name)
        self.setWindowIcon(build_app_icon())
        self.setMinimumSize(1100, 720)

        self.organizer_page = OrganizerPage()
        self.copy_page = CopyPage(default_workers=default_workers)
        self.inventory_page = InventoryPage()
        self.pages = [self.organizer_page, self.copy_page, self.inventory_page]

        self._build_ui(app_name, version)

    # ==================================================================================
    # UI construction
    # ==================================================================================
    def _build_ui(self, app_name: str, version: str) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar(app_name, version))

        content = QWidget()
        content.setObjectName("contentArea")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("pageHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(28, 18, 28, 16)
        header_layout.setSpacing(2)
        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        self.page_subtitle = QLabel()
        self.page_subtitle.setObjectName("pageSubtitle")
        header_layout.addWidget(self.page_title)
        header_layout.addWidget(self.page_subtitle)
        content_layout.addWidget(header)

        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        for page in self.pages:
            wrapper = QWidget()
            lay = QVBoxLayout(wrapper)
            lay.setContentsMargins(24, 20, 24, 20)
            lay.addWidget(page)
            self.stack.addWidget(wrapper)
        content_layout.addWidget(self.stack, 1)
        root.addWidget(content, 1)
        self.setCentralWidget(central)

        self.status_label = QLabel("Ready")
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().setSizeGripEnabled(True)

        self._nav_group.idClicked.connect(self.set_current_page)
        self._theme_group.idClicked.connect(lambda i: self.theme_mode_requested.emit(THEME_OPTIONS[i][0]))
        toggle = QShortcut(QKeySequence("Ctrl+Shift+L"), self)
        toggle.activated.connect(self.theme_toggle_requested)
        self.set_current_page(0)

    def _build_sidebar(self, app_name: str, version: str) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(230)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 22, 0, 16)
        layout.setSpacing(2)

        brand = QHBoxLayout()
        brand.setContentsMargins(18, 0, 18, 0)
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(build_app_icon().pixmap(34, 34))
        logo.setStyleSheet("background: transparent;")
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(app_name)
        title.setObjectName("brandTitle")
        subtitle = QLabel("File operations suite")
        subtitle.setObjectName("brandSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        brand.addWidget(logo)
        brand.addLayout(titles, 1)
        layout.addLayout(brand)
        layout.addSpacing(26)

        section = QLabel("WORKSPACE")
        section.setObjectName("sidebarSection")
        layout.addWidget(section)
        layout.addSpacing(6)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self.nav_buttons: list[QPushButton] = []
        for i, (text, tip) in enumerate((
            ("Organizer", "Sort files into folders by rules, category or date"),
            ("Copy Toolkit", "Copy files from a folder or a list file"),
            ("File Inventory", "Tabular listing of files and folders with export"),
        )):
            button = QPushButton(text)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setToolTip(f"{tip}  (Ctrl+{i + 1})")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setShortcut(f"Ctrl+{i + 1}")
            self._nav_group.addButton(button, i)
            self.nav_buttons.append(button)
            layout.addWidget(button)

        layout.addStretch(1)
        layout.addWidget(self._build_theme_switch())
        layout.addSpacing(14)
        footer = QLabel(f"Version {version}" if version else "")
        footer.setObjectName("sidebarFooter")
        footer.setContentsMargins(18, 0, 18, 0)
        layout.addWidget(footer)
        return sidebar

    def _build_theme_switch(self) -> QWidget:
        holder = QWidget()
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        section = QLabel("APPEARANCE")
        section.setObjectName("sidebarSection")
        outer.addWidget(section)

        frame = QFrame()
        frame.setObjectName("themeSwitch")
        row = QHBoxLayout(frame)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self._theme_group = QButtonGroup(self)
        self._theme_group.setExclusive(True)
        for i, (_key, text, tip) in enumerate(THEME_OPTIONS):
            button = QPushButton(text)
            button.setObjectName("themeOption")
            button.setCheckable(True)
            button.setToolTip(tip + ("  (Ctrl+Shift+L toggles light/dark)" if i < 2 else ""))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self._theme_group.addButton(button, i)
            row.addWidget(button, 1)
        wrap = QHBoxLayout()
        wrap.setContentsMargins(16, 0, 16, 0)
        wrap.addWidget(frame)
        outer.addLayout(wrap)
        return holder

    # ==================================================================================
    # Public slots / API
    # ==================================================================================
    @Slot(int)
    def set_current_page(self, index: int) -> None:
        if not 0 <= index < len(self.pages):
            return
        self.stack.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)
        page = self.pages[index]
        self.page_title.setText(page.TITLE)
        self.page_subtitle.setText(page.SUBTITLE)
        self.page_changed.emit(index)

    @Slot(str)
    def set_theme_mode(self, mode: str) -> None:
        """Reflects the active theme mode in the sidebar switch (does not emit)."""
        for i, (key, _text, _tip) in enumerate(THEME_OPTIONS):
            if key == mode:
                self._theme_group.button(i).setChecked(True)

    @Slot(str)
    def show_status(self, message: str) -> None:
        self.status_label.setText(message)

    def set_close_guard(self, guard: Callable[[], bool]) -> None:
        """``guard()`` is called on close; returning False keeps the window open."""
        self._close_guard = guard

    # -- message boxes (used by controllers) --------------------------------------------
    @Slot(str, str)
    def show_error(self, title: str, message: str) -> None:
        QMessageBox.critical(self, title, message)

    @Slot(str, str)
    def show_warning(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    @Slot(str, str)
    def show_info(self, title: str, message: str) -> None:
        QMessageBox.information(self, title, message)

    def confirm(self, title: str, message: str, ok_text: str = "Continue", cancel_text: str = "Cancel",
                icon: QMessageBox.Icon = QMessageBox.Icon.Question) -> bool:
        box = QMessageBox(icon, title, message, QMessageBox.StandardButton.NoButton, self)
        ok = box.addButton(ok_text, QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(cancel_text, QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(ok)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is ok

    # ==================================================================================
    # Window state lifecycle
    # ==================================================================================
    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._state_restored:  # showEvent also fires after minimise/restore
            self._state_restored = True
            self._restore_window_state()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._close_guard is not None and not self._close_guard():
            event.ignore()
            return
        self._save_window_state()
        super().closeEvent(event)

    def _save_window_state(self) -> None:
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
        self.settings.setValue("page", self.stack.currentIndex())
        for page in self.pages:
            page.save_settings(self.settings)

    def _restore_window_state(self) -> None:
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        state = self.settings.value("windowState")
        if state:
            self.restoreState(state)
        self._ensure_on_screen()
        for page in self.pages:
            page.restore_settings(self.settings)
        self.set_current_page(self.settings.value("page", 0, type=int))

    def _ensure_on_screen(self) -> None:
        """A monitor may have been disconnected since the geometry was saved."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        if not available.intersects(frame):
            self.resize(min(self.width(), available.width()), min(self.height(), available.height()))
            self.move(available.center() - self.rect().center())
