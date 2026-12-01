"""Copy Toolkit controller: validates the form and runs copy_toolkit in the background."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import QObject, Slot

from src.core import copy_toolkit as ct
from src.core.inventory import split_patterns
from src.core.task_context import TaskContext
from src.views.main_window_view import MainWindow
from src.views.pages.copy_page import CopyPage
from src.workers.task_worker import TaskRunner

RESULT_COLUMNS = ["Status", "File", "Size", "Source", "Destination", "Message"]


def _copy_job(ctx: TaskContext, config: dict) -> ct.CopyResult:
    """Runs in the worker thread. copy_toolkit's own pool does the parallel copying."""
    options = ct.CopyOptions(
        layout=config["layout"],
        on_conflict=config["on_conflict"],
        workers=config["workers"],
        preserve_metadata=config["preserve_metadata"],
        retries=config["retries"],
        dry_run=config["dry_run"],
        report_file=config["report_file"],
        show_progress=False,
        log=ctx.log,
        progress_callback=ctx.progress,
        cancel_event=ctx.cancel_event,
        collect_records=True,
    )
    ctx.progress(0, 0)
    patterns = split_patterns(config["patterns"])
    excludes = split_patterns(config["excludes"], default="")
    if config["mode"] == "folder":
        return ct.copy_from_folder(
            config["source"], config["destination"],
            patterns=patterns, excludes=excludes, recursive=config["recursive"], options=options,
        )
    column = config["column"]
    return ct.copy_from_list(
        config["list_file"], config["destination"], config["list_source"] or None,
        extension=config["extension"] or None,
        list_format=config["list_format"],
        column=int(column) if column.isdigit() else column,
        delimiter=config["delimiter"],
        skip_header=config["skip_header"],
        encoding=config["encoding"],
        patterns=patterns, excludes=excludes, options=options,
    )


def result_to_frame(result: ct.CopyResult) -> pd.DataFrame:
    rows = [
        (r.status, Path(r.source).name, r.size, r.source, r.destination, r.message)
        for r in result.records
    ]
    # the failures reported during scanning (unreadable folders) have no record yet
    recorded = {r.source for r in result.records if r.status == "failed"}
    rows += [("failed", Path(p).name, 0, p, "", e) for p, e in result.failed if p not in recorded]
    df = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    df["Size"] = df["Size"].astype("Int64")
    return df


class CopyController(QObject):
    def __init__(self, window: MainWindow, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.window = window
        self.page: CopyPage = window.copy_page
        self.runner = TaskRunner(self)
        self._dry_run = False

        self.page.run_requested.connect(self.on_run)
        self.page.cancel_requested.connect(self.runner.cancel)
        self.runner.busy_changed.connect(self.page.set_busy)
        self.runner.progress.connect(self.page.task_bar.set_progress)
        self.runner.message.connect(self.page.log.append)
        self.runner.succeeded.connect(self._on_succeeded)
        self.runner.failed.connect(self._on_failed)

    # ----------------------------------------------------------------------------------
    def _validate(self, cfg: dict) -> bool:
        def fail(field: str, title: str, message: str) -> bool:
            self.page.mark_invalid(field)
            self.window.show_warning(title, message)
            return False

        if cfg["mode"] == "folder":
            if not cfg["source"]:
                return fail("source", "Source missing", "Please choose the folder to copy from.")
            if not Path(cfg["source"]).is_dir():
                return fail("source", "Source not found", f"The source folder does not exist:\n{cfg['source']}")
        else:
            if not cfg["list_file"]:
                return fail("list_file", "List file missing", "Please choose the list file.")
            if not Path(cfg["list_file"]).is_file():
                return fail("list_file", "List file not found", f"The list file does not exist:\n{cfg['list_file']}")
            if cfg["list_source"] and not Path(cfg["list_source"]).is_dir():
                return fail("list_source", "Folder not found", f"The folder does not exist:\n{cfg['list_source']}")
            if cfg["delimiter"] is not None and len(cfg["delimiter"]) != 1:
                return fail("delimiter", "Invalid delimiter",
                            "The CSV delimiter must be a single character (use \\t for tab), or empty to auto-detect.")

        dest = cfg["destination"]
        if not dest:
            return fail("destination", "Destination missing", "Please choose the destination folder.")
        src = cfg["source"] if cfg["mode"] == "folder" else (cfg["list_source"] or str(Path(cfg["list_file"]).parent))
        try:
            src_path, dest_path = Path(src).resolve(), Path(dest).resolve()
            if cfg["mode"] == "folder" and cfg["recursive"] and (dest_path == src_path or src_path in dest_path.parents):
                return fail("destination", "Invalid destination",
                            "The destination is inside the source folder. Copying recursively would copy "
                            "the copies again – choose a folder outside the source.")
        except OSError:
            pass
        return True

    @Slot(dict)
    def on_run(self, cfg: dict) -> None:
        if self.runner.is_running or not self._validate(cfg):
            return
        if not cfg["dry_run"] and cfg["on_conflict"] == "overwrite" and not self.window.confirm(
            "Overwrite files", "Existing files in the destination will be overwritten. Continue?", "Overwrite"
        ):
            return
        self._dry_run = cfg["dry_run"]
        self.page.reset_stats()
        self.page.results_table.clear()
        self.page.task_bar.set_text("Planning…" if self._dry_run else "Copying…")
        self.runner.start("dry-run" if self._dry_run else "copy", _copy_job, cfg)

    @Slot(str, object)
    def _on_succeeded(self, _name: str, result: object) -> None:
        assert isinstance(result, ct.CopyResult)
        self.page.results_table.set_dataframe(result_to_frame(result))
        problems = len(result.missing) + len(result.failed)
        if self._dry_run:
            volume = ct.format_size(sum(r.size for r in result.records if r.status == ct.STATUS_PLANNED))
            self.page.set_stats(result.planned, 0, 0, problems, f"{volume} planned")
            text = f"Dry run: {result.planned:,} file(s) would be copied"
        else:
            self.page.set_stats(result.planned, result.copied, result.skipped, problems, ct.format_size(result.bytes_copied))
            speed = ct.format_size(result.bytes_copied / result.elapsed) + "/s" if result.elapsed > 0 else ""
            text = f"{'Cancelled' if result.cancelled else 'Done'} in {result.elapsed:.1f}s – {result.copied:,} copied {speed}"
        if problems:
            text += f", {problems} problem(s)"
        self.page.task_bar.finish(text, not result.cancelled)
        self.window.show_status(text)
        self.page.results_tabs.setCurrentIndex(0)

    @Slot(str, str, str)
    def _on_failed(self, _name: str, message: str, tb: str) -> None:
        self.page.task_bar.finish("Failed", False)
        self.page.log.append(tb)
        self.window.show_error("Copy failed", message)

    def shutdown(self) -> bool:
        return self.runner.shutdown()
