"""
Application entry point.

Constructs the Model, View, and Controllers in the correct order, applies the theme,
then starts the Qt event loop.
"""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from src.controllers.main_controller import MainController
from src.core.copy_toolkit import DEFAULT_WORKERS
from src.models.organizer_model import OrganizerModel
from src.views.main_window_view import MainWindow
from src.views.theme import ThemeManager

APP_NAME = "FolderMaster"
ORG_NAME = "Jovan"
APP_VERSION = "2.0.0"

ROOT_DIR = Path(__file__).resolve().parent / "src"
STYLES_DIR = ROOT_DIR / "assets" / "styles"
DEFAULT_RULES_FILE = ROOT_DIR / "rules" / "rules.json"  # shipped with the app, read-only


def user_rules_file() -> Path:
    """Writable rules file in the per-user app-data folder.

    Windows: %APPDATA%/Jovan/FolderMaster, macOS: ~/Library/Application Support/Jovan/FolderMaster,
    Linux: ~/.local/share/Jovan/FolderMaster. Must be called after the app/org names are set.
    """
    data_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(data_dir) / "rules.json"


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")  # consistent base for the stylesheet on every platform
    app.setFont(QFont("Segoe UI", 10))

    settings = QSettings(ORG_NAME, APP_NAME)
    theme = ThemeManager(app, STYLES_DIR / "default.qss", settings)
    theme.apply()  # before any window exists, so nothing flashes in the wrong theme
    model = OrganizerModel(settings, user_rules_file(), DEFAULT_RULES_FILE)
    view = MainWindow(APP_NAME, ORG_NAME, APP_VERSION, default_workers=DEFAULT_WORKERS)
    controller = MainController(view, model, theme)  # noqa: F841 - keeps the controllers alive

    view.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
