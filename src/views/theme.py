"""
Light / dark theming.

The stylesheet (``assets/styles/default.qss``) is a template: every colour is written as an
``@token`` that is filled in from one of the palettes below when the theme is applied. Small
SVG glyphs (combo arrows, check marks) are generated per theme into the user's cache folder,
because QSS can only reference images by file path.

Modes:
    "light" / "dark"  - fixed palette
    "system"          - follows the OS colour scheme and switches live when it changes
"""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

MODES = ("light", "dark", "system")
SETTINGS_KEY = "appearance/theme"

LIGHT: dict[str, str] = {
    # surfaces
    "bg": "#F3F5F9",
    "surface": "#FFFFFF",
    "surface_alt": "#F6F8FC",
    "surface_hover": "#F1F5FB",
    "surface_pressed": "#E3EAF5",
    "input_bg": "#FFFFFF",
    "input_disabled": "#F3F5F9",
    "alt_row": "#F8FAFC",
    "header_bg": "#EEF2F7",
    "header_hover": "#E2E9F3",
    # lines
    "border": "#DCE2EB",
    "border_soft": "#E8ECF2",
    "border_strong": "#C5CEDB",
    "border_hover": "#9FB0C7",
    "grid": "#EDF0F5",
    # text
    "text": "#1B2433",
    "text_strong": "#0F1E36",
    "text_label": "#344054",
    "text_muted": "#5B6779",
    "text_faint": "#8792A3",
    "text_disabled": "#A0AABA",
    # accent
    "accent": "#0B5CD5",
    "accent_hover": "#0A4FB8",
    "accent_pressed": "#083F94",
    "accent_text": "#0B5CD5",
    "accent_soft": "#EAF1FD",
    "accent_disabled": "#9DB9E8",
    "accent_disabled_text": "#F3F7FD",
    "on_accent": "#FFFFFF",
    "selection": "#DCE8FB",
    "selection_text": "#0B2A5B",
    # status
    "danger": "#C62828",
    "danger_soft": "#FDECEC",
    "danger_border": "#E8B4B4",
    "danger_disabled": "#D9A5A5",
    "danger_disabled_border": "#F0D5D5",
    "invalid_bg": "#FFF7F7",
    "success": "#0B6B3A",
    # sidebar (navy in both themes)
    "sidebar": "#0F1E36",
    "sidebar_border": "#0F1E36",
    "sidebar_hover": "#172A49",
    "sidebar_active": "#1F3A64",
    "sidebar_text": "#C9D3E3",
    "sidebar_muted": "#8EA3C2",
    "sidebar_section": "#6F84A6",
    "sidebar_indicator": "#4C8DFF",
    "sidebar_control": "#172A49",
    "sidebar_control_border": "#253D63",
    # misc
    "tooltip_bg": "#0F1E36",
    "tooltip_text": "#FFFFFF",
    "log_bg": "#0F1E36",
    "log_text": "#D7E1F0",
    "log_border": "#0F1E36",
    "scroll": "#C5CEDB",
    "scroll_hover": "#9FB0C7",
    "track": "#E6EBF2",
    "icon": "#4A5568",
    "icon_disabled": "#AAB1C0",
}

DARK: dict[str, str] = {
    "bg": "#0F141C",
    "surface": "#171D27",
    "surface_alt": "#1C2330",
    "surface_hover": "#212A38",
    "surface_pressed": "#283345",
    "input_bg": "#121821",
    "input_disabled": "#161B23",
    "alt_row": "#1A202B",
    "header_bg": "#1C2330",
    "header_hover": "#253041",
    "border": "#2A3342",
    "border_soft": "#232B38",
    "border_strong": "#364152",
    "border_hover": "#4E5D75",
    "grid": "#222A36",
    "text": "#E3E8F0",
    "text_strong": "#F4F7FB",
    "text_label": "#C2CBD8",
    "text_muted": "#94A0B4",
    "text_faint": "#6E7A8E",
    "text_disabled": "#5A6578",
    "accent": "#2F74E8",
    "accent_hover": "#4A88F0",
    "accent_pressed": "#2563D0",
    "accent_text": "#7EADFF",
    "accent_soft": "#1B2C47",
    "accent_disabled": "#22385C",
    "accent_disabled_text": "#6F83A6",
    "on_accent": "#FFFFFF",
    "selection": "#1F3A63",
    "selection_text": "#E6EFFF",
    "danger": "#F27C7C",
    "danger_soft": "#3A1E23",
    "danger_border": "#6B3036",
    "danger_disabled": "#6E4448",
    "danger_disabled_border": "#3E2A2E",
    "invalid_bg": "#2A1A1D",
    "success": "#5BD08F",
    "sidebar": "#0A0E15",
    "sidebar_border": "#1C2330",
    "sidebar_hover": "#141B26",
    "sidebar_active": "#1A2638",
    "sidebar_text": "#B9C4D6",
    "sidebar_muted": "#7D8CA5",
    "sidebar_section": "#5E6E89",
    "sidebar_indicator": "#5B9BFF",
    "sidebar_control": "#121925",
    "sidebar_control_border": "#222D3F",
    "tooltip_bg": "#E3E8F0",
    "tooltip_text": "#0F141C",
    "log_bg": "#0A0E15",
    "log_text": "#C9D4E3",
    "log_border": "#2A3342",
    "scroll": "#364152",
    "scroll_hover": "#4E5D75",
    "track": "#252E3C",
    "icon": "#AEB8C8",
    "icon_disabled": "#4E596B",
}

PALETTES = {"light": LIGHT, "dark": DARK}

_ICONS = {
    "chevron-down": '<polyline points="6 9 12 15 18 9"/>',
    "chevron-up": '<polyline points="6 15 12 9 18 15"/>',
    "check": '<polyline points="5 12.5 10 17.5 19 7"/>',
}
_TOKEN = re.compile(r"@([a-z_]+)")


def _svg(body: str, color: str, stroke: float) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


class ThemeManager(QObject):
    """Applies the stylesheet + QPalette for the chosen mode and persists the choice."""

    theme_changed = Signal(str)  # effective theme: "light" or "dark"

    def __init__(self, app: QApplication, template_path: Path, settings: QSettings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app = app
        self._template = template_path.read_text(encoding="utf-8") if template_path.is_file() else ""
        self._settings = settings
        mode = str(settings.value(SETTINGS_KEY, "system"))
        self._mode = mode if mode in MODES else "system"
        self._effective = ""
        self._icon_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)) / "theme-icons"
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._on_system_scheme_changed)

    # -- public API ---------------------------------------------------------------------
    @property
    def mode(self) -> str:
        return self._mode

    @property
    def effective(self) -> str:
        return self._effective

    @property
    def is_dark(self) -> bool:
        return self._effective == "dark"

    @Slot(str)
    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            return
        self._mode = mode
        self._settings.setValue(SETTINGS_KEY, mode)
        self.apply()

    @Slot()
    def toggle(self) -> None:
        """Switch between light and dark (leaves "system" mode)."""
        self.set_mode("light" if self.is_dark else "dark")

    def apply(self) -> None:
        hints = QGuiApplication.styleHints()
        if self._mode == "system":
            hints.unsetColorScheme()  # report the real OS scheme again
            effective = "dark" if hints.colorScheme() == Qt.ColorScheme.Dark else "light"
        else:
            effective = self._mode
            # also tints native window chrome (e.g. the Windows title bar)
            hints.setColorScheme(Qt.ColorScheme.Dark if effective == "dark" else Qt.ColorScheme.Light)
        if effective == self._effective:
            return
        self._effective = effective
        tokens = dict(PALETTES[effective])
        tokens.update(self._write_icons(effective, tokens))
        self._app.setPalette(_build_palette(tokens))
        self._app.setStyleSheet(_TOKEN.sub(lambda m: tokens.get(m.group(1), m.group(0)), self._template))
        self.theme_changed.emit(effective)

    # -- internals ----------------------------------------------------------------------
    @Slot(Qt.ColorScheme)
    def _on_system_scheme_changed(self, _scheme: Qt.ColorScheme) -> None:
        if self._mode == "system":
            self.apply()

    def _write_icons(self, theme: str, tokens: dict[str, str]) -> dict[str, str]:
        """Writes the theme's SVG glyphs and returns ``icon_*`` tokens holding their paths."""
        variants = {
            "chevron_down": ("chevron-down", tokens["icon"], 2.5),
            "chevron_down_disabled": ("chevron-down", tokens["icon_disabled"], 2.5),
            "chevron_up": ("chevron-up", tokens["icon"], 2.5),
            "chevron_up_disabled": ("chevron-up", tokens["icon_disabled"], 2.5),
            "chevron_down_on_accent": ("chevron-down", tokens["on_accent"], 2.5),
            "check": ("check", tokens["on_accent"], 3.2),
        }
        paths: dict[str, str] = {}
        try:
            self._icon_dir.mkdir(parents=True, exist_ok=True)
            for key, (shape, color, stroke) in variants.items():
                path = self._icon_dir / f"{theme}-{key}.svg"
                content = _svg(_ICONS[shape], color, stroke)
                if not path.is_file() or path.read_text(encoding="utf-8") != content:
                    path.write_text(content, encoding="utf-8")
                paths[f"icon_{key}"] = path.as_posix()
        except OSError:
            pass  # unwritable cache: arrows fall back to the style's defaults
        return {k: paths.get(k, "none") for k in (f"icon_{v}" for v in variants)}


def _build_palette(t: dict[str, str]) -> QPalette:
    """QPalette matching the tokens, for everything the stylesheet does not cover
    (message boxes, tree branch arrows, placeholder text, Fusion-drawn sub-controls)."""
    c = lambda key: QColor(t[key])  # noqa: E731
    p = QPalette()
    role, group = QPalette.ColorRole, QPalette.ColorGroup
    for g in (group.Active, group.Inactive):
        p.setColor(g, role.Window, c("bg"))
        p.setColor(g, role.WindowText, c("text"))
        p.setColor(g, role.Base, c("input_bg"))
        p.setColor(g, role.AlternateBase, c("alt_row"))
        p.setColor(g, role.Text, c("text"))
        p.setColor(g, role.Button, c("surface"))
        p.setColor(g, role.ButtonText, c("text"))
        p.setColor(g, role.BrightText, c("on_accent"))
        p.setColor(g, role.Highlight, c("accent"))
        p.setColor(g, role.HighlightedText, c("on_accent"))
        p.setColor(g, role.ToolTipBase, c("tooltip_bg"))
        p.setColor(g, role.ToolTipText, c("tooltip_text"))
        p.setColor(g, role.PlaceholderText, c("text_faint"))
        p.setColor(g, role.Link, c("accent_text"))
        p.setColor(g, role.Light, c("surface_hover"))
        p.setColor(g, role.Midlight, c("border_soft"))
        p.setColor(g, role.Mid, c("border"))
        p.setColor(g, role.Dark, c("border_strong"))
        p.setColor(g, role.Shadow, QColor(0, 0, 0, 90))
    for r in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
        p.setColor(group.Disabled, r, c("text_disabled"))
    p.setColor(group.Disabled, role.Base, c("input_disabled"))
    p.setColor(group.Disabled, role.Button, c("input_disabled"))
    p.setColor(group.Disabled, role.Window, c("bg"))
    p.setColor(group.Disabled, role.Highlight, c("border_strong"))
    return p
