"""Organizer controller: translates OrganizerPage intents into model updates and background jobs."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import QObject, Slot
from PySide6.QtWidgets import QMessageBox

from src.core import organizer
from src.core.organizer import MoveRecord, PlannedMove
from src.core.task_context import TaskContext
from src.models.organizer_model import OrganizerModel
from src.views.main_window_view import MainWindow
from src.views.pages.organizer_page import OrganizerPage
from src.workers.task_worker import TaskRunner

RESULT_COLUMNS = ["Status", "File", "Group", "Destination", "Source", "Message"]


# --------------------------------------------------------------------------------------
# Background jobs (run in the TaskRunner thread - no Qt widgets here)
# --------------------------------------------------------------------------------------
def _plan(config: dict) -> list[PlannedMove]:
    source = config["source"]
    hidden = config["include_hidden"]
    if config["strategy"] == "rules":
        return organizer.plan_by_rules(source, config["rules"], hidden)
    if config["strategy"] == "category":
        return organizer.plan_by_category(source, config["include_other"], hidden)
    return organizer.plan_by_date(source, config["date_format"], hidden)


def _preview_job(ctx: TaskContext, config: dict) -> list[MoveRecord]:
    ctx.progress(0, 0)
    moves = _plan(config)
    ctx.log(f"Preview: {len(moves)} file(s) would be moved.")
    return organizer.preview_records(moves, config["conflict"])


def _organize_job(ctx: TaskContext, config: dict) -> list[MoveRecord]:
    ctx.progress(0, 0)
    moves = _plan(config)
    ctx.log(f"Organising {len(moves)} file(s) in {config['source']} …")
    return organizer.execute_moves(moves, config["conflict"], ctx)


def _undo_job(ctx: TaskContext, records: list[MoveRecord]) -> list[MoveRecord]:
    ctx.log(f"Undoing {len(records)} move(s) …")
    return organizer.undo_moves(records, ctx)


def records_to_frame(records: list[MoveRecord]) -> pd.DataFrame:
    rows = [
        (r.status, Path(r.destination).name or Path(r.source).name, r.group, r.destination, r.source, r.message)
        for r in records
    ]
    return pd.DataFrame(rows, columns=RESULT_COLUMNS)


class OrganizerController(QObject):
    def __init__(self, window: MainWindow, model: OrganizerModel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.page: OrganizerPage = window.organizer_page
        self.model = model
        self.runner = TaskRunner(self)
        self.page.set_date_formats(organizer.DATE_FORMATS)
        self._connect()
        self.model.publish_initial_state()

    def _connect(self) -> None:
        page, model, runner = self.page, self.model, self.runner

        # view intents -> controller
        page.folder_selected.connect(self.on_folder_selected)
        page.back_requested.connect(model.go_back)
        page.rule_save_requested.connect(self.on_save_rule)
        page.rule_delete_requested.connect(self.on_delete_rule)
        page.add_to_batch_requested.connect(self.on_add_to_batch)
        page.preview_requested.connect(self.on_preview)
        page.organize_requested.connect(self.on_organize)
        page.undo_requested.connect(self.on_undo)
        page.cancel_requested.connect(runner.cancel)

        # model state -> view
        model.source_folder_changed.connect(page.set_source_folder)
        model.back_available_changed.connect(page.set_back_enabled)
        model.recent_folders_changed.connect(page.set_recent_folders)
        model.rules_changed.connect(page.set_rules)
        model.undo_available_changed.connect(page.set_undo_enabled)

        # background task -> view
        runner.busy_changed.connect(page.set_busy)
        runner.progress.connect(page.task_bar.set_progress)
        runner.message.connect(page.log.append)
        runner.succeeded.connect(self._on_task_succeeded)
        runner.failed.connect(self._on_task_failed)
        runner.cancelled.connect(lambda _n: page.task_bar.finish("Cancelled", False))
        runner.finished.connect(lambda _n: page.set_undo_enabled(bool(model.undo_log)))

    # ----------------------------------------------------------------------------------
    # Folder navigation
    # ----------------------------------------------------------------------------------
    @Slot(str)
    def on_folder_selected(self, path: str) -> None:
        if not path:
            return
        if not Path(path).is_dir():
            self.window.show_warning("Folder not found", f"The folder does not exist:\n{path}")
            return
        self.model.set_source_folder(path)
        self.window.show_status(f"Folder: {path}")

    # ----------------------------------------------------------------------------------
    # Rules
    # ----------------------------------------------------------------------------------
    @Slot(str, str, list)
    def on_save_rule(self, name: str, folder: str, extensions: list) -> None:
        if not name or not extensions:
            self.window.show_warning("Cannot save rule", "The rule name and at least one extension are required.")
            return
        if any(c in folder for c in '<>:"|?*'):
            self.window.show_warning("Invalid folder name", 'The folder name must not contain any of  < > : " | ? *')
            return
        folder_error = organizer.validate_rule_folder(folder)
        if folder_error:
            self.window.show_warning("Invalid folder name", folder_error)
            return
        exists = self.model.has_rule(name)
        if exists and not self.window.confirm("Overwrite rule", f"A rule named '{name}' already exists. Overwrite it?", "Overwrite"):
            return
        try:
            self.model.save_rule(name, extensions, folder)
        except OSError as e:
            self.window.show_error("Cannot save rule", f"The rules file could not be written:\n{e}")
            return
        self.page.update_batch_rule(name, self.model.get_rule(name))
        self.page.rules_combo.setCurrentText(name)
        self.window.show_status(f"Rule '{name}' {'updated' if exists else 'saved'}")

    @Slot(str)
    def on_delete_rule(self, name: str) -> None:
        if not name:
            self.window.show_warning("No rule selected", "Please select the rule you want to delete.")
            return
        if not self.window.confirm("Delete rule", f"Delete the rule '{name}' permanently?", "Delete",
                                   icon=QMessageBox.Icon.Warning):
            return
        try:
            self.model.delete_rule(name)
        except OSError as e:
            self.window.show_error("Cannot delete rule", str(e))
            return
        self.page.remove_batch_rule(name)
        self.window.show_status(f"Rule '{name}' deleted")

    @Slot(str)
    def on_add_to_batch(self, name: str) -> None:
        if not name:
            self.window.show_warning("No rule selected", "Please select a rule to add it to the batch.")
            return
        if not self.page.add_batch_rule(name, self.model.get_rule(name)):
            self.window.show_warning("Duplicate rule", f"The rule '{name}' is already in the batch.")

    # ----------------------------------------------------------------------------------
    # Preview / organise / undo
    # ----------------------------------------------------------------------------------
    def _validate(self, config: dict) -> bool:
        source = config["source"]
        if not source:
            self.window.show_warning("No folder selected", "Please choose the folder you want to organise.")
            return False
        if not Path(source).is_dir():
            self.window.show_warning("Folder not found", f"The folder does not exist:\n{source}")
            return False
        if config["strategy"] == "rules" and not config["rules"]:
            self.window.show_warning("Empty batch", "Add at least one rule to the batch (Rule → Add to batch).")
            return False
        if self.runner.is_running:
            self.window.show_warning("Busy", "Another operation is still running.")
            return False
        return True

    @Slot(dict)
    def on_preview(self, config: dict) -> None:
        if not self._validate(config):
            return
        self.page.task_bar.set_text("Building preview…")
        self.runner.start("preview", _preview_job, config)

    @Slot(dict)
    def on_organize(self, config: dict) -> None:
        if not self._validate(config):
            return
        strategy = {"rules": "the rules in the batch", "category": "file category", "date": "modification date"}[config["strategy"]]
        undo_note = "You can undo this run afterwards with \"Undo last run\"."
        if config["conflict"] == "overwrite":
            undo_note += ("\n\nFiles that get overwritten are kept in a hidden backup folder until the run can no "
                          "longer be undone (next run or closing the app) - then they are deleted for good.")
        if not self.window.confirm(
            "Organise files",
            f"Move the files in\n{config['source']}\ninto sub-folders by {strategy}?\n\n{undo_note}",
            "Organise",
        ):
            return
        self.page.task_bar.set_text("Organising…")
        self.runner.start("organize", _organize_job, config)

    @Slot()
    def on_undo(self) -> None:
        records = self.model.undo_log
        if not records or self.runner.is_running:
            return
        if not self.window.confirm("Undo last run", f"Move {len(records)} file(s) back to their original location?", "Undo"):
            return
        self.page.task_bar.set_text("Undoing…")
        self.runner.start("undo", _undo_job, records)

    # ----------------------------------------------------------------------------------
    # Task results (GUI thread)
    # ----------------------------------------------------------------------------------
    @Slot(str, object)
    def _on_task_succeeded(self, name: str, records: object) -> None:
        records = list(records or [])
        self.page.results_table.set_dataframe(records_to_frame(records))
        self.page.results_tabs.setCurrentIndex(0)
        counts = pd.Series([r.status for r in records]).value_counts().to_dict() if records else {}
        summary = ", ".join(f"{v} {k}" for k, v in counts.items()) or "no files to move"

        if name == "preview":
            self.page.task_bar.finish(f"Preview: {len(records)} file(s) – {summary}")
        elif name == "organize":
            self.model.set_undo_log(records)
            cancelled = " (cancelled)" if self.runner.cancel_requested else ""
            self.page.task_bar.finish(f"Organised{cancelled}: {summary}", not cancelled)
            self.window.show_status(f"Organise finished – {summary}")
        elif name == "undo":
            # Keep what could not be restored (failed / cancelled) so the user can retry the undo.
            remaining = organizer.remaining_after_undo(records)
            self.model.set_undo_log(remaining, discard_dropped=False)
            more = f" – {len(remaining)} file(s) can still be undone" if remaining else ""
            self.page.task_bar.finish(f"Undo finished: {summary}{more}", not remaining)
            self.window.show_status(f"Undo finished – {summary}{more}")
        # refresh the tree (QFileSystemModel watches the folder, this just re-roots it)
        if self.model.source_folder:
            self.page.set_source_folder(self.model.source_folder)

    @Slot(str, str, str)
    def _on_task_failed(self, name: str, message: str, tb: str) -> None:
        self.page.task_bar.finish(f"{name.capitalize()} failed", False)
        self.page.log.append(tb)
        self.window.show_error("Operation failed", message)

    def shutdown(self) -> bool:
        return self.runner.shutdown()
