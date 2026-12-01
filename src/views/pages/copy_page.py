"""Copy Toolkit page - GUI for src/core/copy_toolkit.py. Presentation only."""
from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.views.widgets.common import (
    Card,
    LogPanel,
    PathField,
    PathMode,
    SegmentedControl,
    StatTile,
    TaskBar,
    field_label,
    hint_label,
    make_button,
    set_invalid,
)
from src.views.widgets.data_table import DataTablePanel

LIST_FILTER = "List files (*.txt *.csv *.tsv *.json *.lst);;All files (*)"
LAYOUT_CHOICES = [("flat", "Flat – all files in one folder"), ("preserve", "Preserve folder structure")]
CONFLICT_CHOICES = [
    ("update", "Update – copy only if newer or different size"),
    ("overwrite", "Overwrite – always copy"),
    ("skip", "Skip – never touch existing files"),
    ("rename", "Rename – keep both copies"),
]
FORMAT_CHOICES = [("auto", "Auto-detect"), ("lines", "Plain text (one per line)"), ("csv", "CSV / TSV"), ("json", "JSON")]


class CopyPage(QWidget):
    TITLE = "Copy Toolkit"
    SUBTITLE = "Fast multithreaded copying from a folder or from a list of file names (txt, csv, json)."

    run_requested = Signal(dict)  # config; config["dry_run"] tells preview from real run
    cancel_requested = Signal()

    def __init__(self, default_workers: int = 8, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._default_workers = default_workers
        self._build_ui()
        self._connect_widgets()
        self._on_mode_changed(self.mode.current_key())

    # ==================================================================================
    # UI construction
    # ==================================================================================
    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        root.addWidget(splitter)

        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(430)
        holder = QWidget()
        holder.setObjectName("pageScrollViewport")
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 6, 0)
        holder_layout.setSpacing(12)
        holder_layout.addWidget(self._build_source_card())
        holder_layout.addWidget(self._build_options_card())
        holder_layout.addStretch(1)
        scroll.setWidget(holder)
        splitter.addWidget(scroll)

        splitter.addWidget(self._build_results_card())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([460, 760])
        self.splitter = splitter

    def _build_source_card(self) -> Card:
        card = Card("What to copy")
        self.mode = SegmentedControl([("folder", "From folder"), ("list", "From list file")])
        card.body.addWidget(self.mode)

        self.mode_stack = QStackedWidget()

        # -- folder mode ------------------------------------------------------------------
        folder_page = QWidget()
        folder_form = QFormLayout(folder_page)
        folder_form.setContentsMargins(0, 6, 0, 0)
        self.folder_source = PathField(PathMode.FOLDER, "Folder or network share (\\\\server\\share)…")
        self.recursive_check = QCheckBox("Include sub-folders")
        self.recursive_check.setChecked(True)
        folder_form.addRow(field_label("Source folder"), self.folder_source)
        folder_form.addRow("", self.recursive_check)
        self.mode_stack.addWidget(folder_page)

        # -- list mode --------------------------------------------------------------------
        list_page = QWidget()
        list_form = QFormLayout(list_page)
        list_form.setContentsMargins(0, 6, 0, 0)
        self.list_file = PathField(PathMode.OPEN_FILE, "txt / csv / tsv / json…", LIST_FILTER, "Select list file")
        self.list_source = PathField(PathMode.FOLDER, "Defaults to the list file's folder")
        self.extension_edit = QLineEdit()
        self.extension_edit.setPlaceholderText("e.g. .xml – appended to names listed without extension")
        self.format_combo = QComboBox()
        for key, label in FORMAT_CHOICES:
            self.format_combo.addItem(label, key)
        self.column_edit = QLineEdit("0")
        self.column_edit.setToolTip("CSV column index (0 = first) or header name, or JSON key")
        self.delimiter_edit = QLineEdit()
        self.delimiter_edit.setPlaceholderText("auto")
        self.delimiter_edit.setMaxLength(2)
        self.delimiter_edit.setToolTip("CSV delimiter, empty = auto-detect. Use \\t for tab.")
        self.skip_header_check = QCheckBox("First row is a header")
        self.encoding_edit = QLineEdit()
        self.encoding_edit.setPlaceholderText("auto (UTF-8, fallback cp1252)")

        csv_row = QHBoxLayout()
        csv_row.setSpacing(8)
        csv_row.addWidget(self.column_edit, 2)
        csv_row.addWidget(field_label("Delimiter"))
        csv_row.addWidget(self.delimiter_edit, 1)

        list_form.addRow(field_label("List file"), self.list_file)
        list_form.addRow(field_label("Look in"), self.list_source)
        list_form.addRow(field_label("Extension"), self.extension_edit)
        list_form.addRow(field_label("Format"), self.format_combo)
        list_form.addRow(field_label("Column"), csv_row)
        list_form.addRow("", self.skip_header_check)
        list_form.addRow(field_label("Encoding"), self.encoding_edit)
        list_form.addRow("", hint_label("Entries may be names, relative or absolute paths, folders or globs (*.xml)."))
        self.mode_stack.addWidget(list_page)

        card.body.addWidget(self.mode_stack)

        dest_form = QFormLayout()
        self.destination = PathField(PathMode.FOLDER, "Destination folder (created if missing)")
        dest_form.addRow(field_label("Destination"), self.destination)
        card.body.addLayout(dest_form)
        return card

    def _build_options_card(self) -> Card:
        card = Card("Options")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.patterns_edit = QLineEdit("*")
        self.patterns_edit.setToolTip("Comma-separated include globs, e.g. *.xml, *.log")
        self.excludes_edit = QLineEdit()
        self.excludes_edit.setPlaceholderText("e.g. *.tmp, Archive")
        self.layout_combo = QComboBox()
        for key, label in LAYOUT_CHOICES:
            self.layout_combo.addItem(label, key)
        self.conflict_combo = QComboBox()
        for key, label in CONFLICT_CHOICES:
            self.conflict_combo.addItem(label, key)

        perf = QHBoxLayout()
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 64)
        self.workers_spin.setValue(self._default_workers)
        self.workers_spin.setToolTip("Parallel copy threads - higher values help on network shares and SSDs")
        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(0, 10)
        self.retries_spin.setValue(2)
        self.retries_spin.setToolTip("Extra attempts per file on transient errors (locked file, network hiccup)")
        perf.addWidget(self.workers_spin)
        perf.addWidget(field_label("Retries"))
        perf.addWidget(self.retries_spin)
        perf.addStretch(1)

        self.metadata_check = QCheckBox("Preserve timestamps and permissions")
        self.metadata_check.setChecked(True)
        self.report_file = PathField(PathMode.SAVE_FILE, "Optional – append missing/failed entries to a file",
                                     "Text files (*.txt *.log);;All files (*)", "Report file")

        form.addRow(field_label("Include"), self.patterns_edit)
        form.addRow(field_label("Exclude"), self.excludes_edit)
        form.addRow(field_label("Layout"), self.layout_combo)
        form.addRow(field_label("Existing files"), self.conflict_combo)
        form.addRow(field_label("Threads"), perf)
        form.addRow("", self.metadata_check)
        form.addRow(field_label("Report"), self.report_file)
        card.body.addLayout(form)

        buttons = QHBoxLayout()
        self.dry_run_button = make_button("Dry run", "", "List what would be copied without copying anything")
        self.start_button = make_button("Start copy", "primary")
        buttons.addStretch(1)
        buttons.addWidget(self.dry_run_button)
        buttons.addWidget(self.start_button)
        card.body.addLayout(buttons)
        return card

    def _build_results_card(self) -> Card:
        card = Card("Results")
        self.task_bar = TaskBar()
        card.body.addWidget(self.task_bar)

        stats = QGridLayout()
        stats.setSpacing(10)
        self.stat_planned = StatTile("Planned")
        self.stat_copied = StatTile("Copied")
        self.stat_skipped = StatTile("Skipped")
        self.stat_problems = StatTile("Missing / failed")
        self.stat_volume = StatTile("Data copied")
        for i, tile in enumerate((self.stat_planned, self.stat_copied, self.stat_skipped, self.stat_problems, self.stat_volume)):
            stats.addWidget(tile, 0, i)
        card.body.addLayout(stats)

        self.results_tabs = QTabWidget()
        self.results_table = DataTablePanel(export_basename="copy_results")
        self.log = LogPanel()
        for widget, title in ((self.results_table, "Files"), (self.log, "Log")):
            wrap = QWidget()
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(10, 10, 10, 10)
            lay.addWidget(widget)
            self.results_tabs.addTab(wrap, title)
        card.body.addWidget(self.results_tabs, 1)
        return card

    def _connect_widgets(self) -> None:
        self.mode.current_changed.connect(self._on_mode_changed)
        self.dry_run_button.clicked.connect(lambda: self.run_requested.emit(self.collect_config(dry_run=True)))
        self.start_button.clicked.connect(lambda: self.run_requested.emit(self.collect_config(dry_run=False)))
        self.task_bar.cancel_clicked.connect(self.cancel_requested)
        self.delimiter_edit.textChanged.connect(lambda _t: set_invalid(self.delimiter_edit, False))

    @Slot(str)
    def _on_mode_changed(self, key: str) -> None:
        index = 0 if key == "folder" else 1
        # A QStackedWidget is as tall as its largest page; ignore hidden pages so the
        # short "folder" form doesn't leave a gap the size of the "list" form.
        for i in range(self.mode_stack.count()):
            policy = QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored
            self.mode_stack.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred, policy)
        self.mode_stack.setCurrentIndex(index)
        self.mode_stack.adjustSize()

    # ==================================================================================
    # State
    # ==================================================================================
    def collect_config(self, dry_run: bool) -> dict:
        delimiter = self.delimiter_edit.text()
        if delimiter == "\\t":
            delimiter = "\t"
        return {
            "mode": self.mode.current_key(),
            "dry_run": dry_run,
            "source": self.folder_source.text(),
            "recursive": self.recursive_check.isChecked(),
            "list_file": self.list_file.text(),
            "list_source": self.list_source.text(),
            "extension": self.extension_edit.text().strip(),
            "list_format": self.format_combo.currentData(),
            "column": self.column_edit.text().strip() or "0",
            "delimiter": delimiter or None,
            "skip_header": self.skip_header_check.isChecked(),
            "encoding": self.encoding_edit.text().strip() or None,
            "destination": self.destination.text(),
            "patterns": self.patterns_edit.text(),
            "excludes": self.excludes_edit.text(),
            "layout": self.layout_combo.currentData(),
            "on_conflict": self.conflict_combo.currentData(),
            "workers": self.workers_spin.value(),
            "retries": self.retries_spin.value(),
            "preserve_metadata": self.metadata_check.isChecked(),
            "report_file": self.report_file.text() or None,
        }

    def mark_invalid(self, field: str) -> None:
        widget = {
            "source": self.folder_source.line_edit,
            "list_file": self.list_file.line_edit,
            "list_source": self.list_source.line_edit,
            "destination": self.destination.line_edit,
            "delimiter": self.delimiter_edit,
        }.get(field)
        if widget is not None:
            set_invalid(widget, True)
            widget.setFocus()

    @Slot(bool)
    def set_busy(self, busy: bool) -> None:
        self.dry_run_button.setEnabled(not busy)
        self.start_button.setEnabled(not busy)
        self.mode.setEnabled(not busy)
        self.results_table.set_export_enabled(not busy)
        self.task_bar.set_busy(busy)

    def set_stats(self, planned: int, copied: int, skipped: int, problems: int, volume: str) -> None:
        self.stat_planned.set_value(f"{planned:,}")
        self.stat_copied.set_value(f"{copied:,}")
        self.stat_skipped.set_value(f"{skipped:,}")
        self.stat_problems.set_value(f"{problems:,}", "danger" if problems else "")
        self.stat_volume.set_value(volume)

    def reset_stats(self) -> None:
        for tile in (self.stat_planned, self.stat_copied, self.stat_skipped, self.stat_problems, self.stat_volume):
            tile.set_value("–")

    # ==================================================================================
    # Settings persistence
    # ==================================================================================
    _TEXT_FIELDS = ("folder_source", "list_file", "list_source", "destination", "report_file")
    _LINE_EDITS = ("extension_edit", "column_edit", "delimiter_edit", "encoding_edit", "patterns_edit", "excludes_edit")
    _COMBOS = ("format_combo", "layout_combo", "conflict_combo")

    def save_settings(self, settings: QSettings) -> None:
        settings.beginGroup("copy")
        settings.setValue("mode", self.mode.current_key())
        for name in self._TEXT_FIELDS:
            settings.setValue(name, getattr(self, name).text())
        for name in self._LINE_EDITS:
            settings.setValue(name, getattr(self, name).text())
        for name in self._COMBOS:
            settings.setValue(name, getattr(self, name).currentData())
        settings.setValue("recursive", self.recursive_check.isChecked())
        settings.setValue("skipHeader", self.skip_header_check.isChecked())
        settings.setValue("metadata", self.metadata_check.isChecked())
        settings.setValue("workers", self.workers_spin.value())
        settings.setValue("retries", self.retries_spin.value())
        settings.setValue("splitter", self.splitter.saveState())
        settings.endGroup()

    def restore_settings(self, settings: QSettings) -> None:
        settings.beginGroup("copy")
        self.mode.set_current_key(str(settings.value("mode", "folder")))
        for name in self._TEXT_FIELDS:
            value = settings.value(name)
            if value:
                getattr(self, name).set_text(str(value))
        for name in self._LINE_EDITS:
            value = settings.value(name)
            if value is not None:
                getattr(self, name).setText(str(value))
        for name in self._COMBOS:
            combo = getattr(self, name)
            index = combo.findData(settings.value(name))
            if index >= 0:
                combo.setCurrentIndex(index)
        self.recursive_check.setChecked(settings.value("recursive", True, type=bool))
        self.skip_header_check.setChecked(settings.value("skipHeader", False, type=bool))
        self.metadata_check.setChecked(settings.value("metadata", True, type=bool))
        self.workers_spin.setValue(settings.value("workers", self._default_workers, type=int))
        self.retries_spin.setValue(settings.value("retries", 2, type=int))
        state = settings.value("splitter")
        if state:
            self.splitter.restoreState(state)
        settings.endGroup()
