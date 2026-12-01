"""
Organizer state (evolved from the original AppModel).

Holds the organisation rules, the active folder with back-navigation history, the recent
folders list and the undo log of the last run. Emits signals whenever that state changes.
Lives in the GUI thread; background work is done by the controller's TaskRunner.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Signal

from src.core.organizer import MoveRecord, discard_backups
from src.core.rule_config_handler import DEFAULT_RULES_FILE, RuleConfigHandler


class OrganizerModel(QObject):
    source_folder_changed = Signal(str)
    back_available_changed = Signal(bool)
    recent_folders_changed = Signal(list)
    rules_changed = Signal(dict)
    undo_available_changed = Signal(bool)

    MAX_RECENT_FOLDERS = 10

    def __init__(self, settings: QSettings, rules_file: str | Path = DEFAULT_RULES_FILE,
                 default_rules_file: str | Path | None = DEFAULT_RULES_FILE,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.rule_handler = RuleConfigHandler(rules_file, default_rules_file)
        self.source_folder = ""
        self._history: list[str] = []
        self._undo_log: list[MoveRecord] = []
        recent = settings.value("recentFolders", []) or []
        self.recent_folders: list[str] = [recent] if isinstance(recent, str) else list(recent)

    def publish_initial_state(self) -> None:
        self.rules_changed.emit(self.rules)
        self.recent_folders_changed.emit(self.recent_folders)
        self.back_available_changed.emit(False)
        self.undo_available_changed.emit(False)

    # -- folder navigation ------------------------------------------------------------
    def set_source_folder(self, path: str) -> None:
        path = str(Path(path))
        if path == self.source_folder:
            return
        if self.source_folder:
            self._history.append(self.source_folder)
        self.source_folder = path
        self._remember_recent(path)
        self.source_folder_changed.emit(path)
        self.back_available_changed.emit(bool(self._history))

    def go_back(self) -> None:
        if not self._history:
            return
        self.source_folder = self._history.pop()
        self.source_folder_changed.emit(self.source_folder)
        self.back_available_changed.emit(bool(self._history))

    def _remember_recent(self, path: str) -> None:
        folders = [f for f in self.recent_folders if f.lower() != path.lower()]
        folders.insert(0, path)
        self.recent_folders = folders[: self.MAX_RECENT_FOLDERS]
        self._settings.setValue("recentFolders", self.recent_folders)
        self.recent_folders_changed.emit(self.recent_folders)

    # -- rules ------------------------------------------------------------------------
    @property
    def rules(self) -> dict[str, dict]:
        return dict(self.rule_handler.data)

    def get_rule(self, name: str) -> dict:
        return dict(self.rule_handler.get_custom_rule(name))

    def has_rule(self, name: str) -> bool:
        return name in self.rule_handler.data

    def save_rule(self, name: str, extensions: list[str], folder: str) -> None:
        self.rule_handler.add_custom_rule(name, extensions, folder)
        self.rules_changed.emit(self.rules)

    def delete_rule(self, name: str) -> None:
        self.rule_handler.remove_custom_rule(name)
        self.rules_changed.emit(self.rules)

    # -- undo log ---------------------------------------------------------------------
    @property
    def undo_log(self) -> list[MoveRecord]:
        return list(self._undo_log)

    def set_undo_log(self, records: list[MoveRecord], discard_dropped: bool = True) -> None:
        """Replace the undo log.

        With ``discard_dropped`` the backups of overwritten files belonging to records that are
        dropped are deleted - once a move can't be undone any more, its backup has no purpose.
        Pass False after an undo: those records were processed, and a backup that couldn't be
        restored must stay on disk.
        """
        new_log = [r for r in records if r.status == "moved"]
        if discard_dropped:
            kept_backups = {r.backup for r in new_log if r.backup}
            discard_backups(r for r in self._undo_log if r.backup and r.backup not in kept_backups)
        self._undo_log = new_log
        self.undo_available_changed.emit(bool(self._undo_log))

    def clear_undo_log(self) -> None:
        self.set_undo_log([])
