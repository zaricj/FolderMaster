"""
Organizer page - presentation only.

All user interactions become Signals; the OrganizerController drives updates through the public
slots. (Same contract as the original MainWindow: no imports from models/ or controllers/.)
"""
from __future__ import annotations

from PySide6.QtCore import QDir, QModelIndex, QPoint, QSettings, QStandardPaths, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFileSystemModel,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QSplitter,
    QStackedWidget,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from src.views.widgets.common import (
    Card,
    LogPanel,
    SegmentedControl,
    TaskBar,
    field_label,
    hint_label,
    make_button,
    set_invalid,
)
from src.views.widgets.data_table import DataTablePanel

NO_RULE = "Select a rule…"
CONFLICT_CHOICES = [
    ("rename", "Keep both (rename new file)"),
    ("skip", "Skip file"),
    ("overwrite", "Overwrite existing file"),
]


class RuleDialog(QDialog):
    """Small modal form to create or edit an organisation rule."""

    def __init__(self, name: str, data: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit rule" if name else "New rule")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("e.g. Invoices")
        self.ext_edit = QLineEdit(", ".join(data.get("extensions", [])))
        self.ext_edit.setPlaceholderText(".pdf, .xlsx, .csv   (use .* for all files)")
        self.folder_edit = QLineEdit(data.get("folder", ""))
        self.folder_edit.setPlaceholderText("Optional – defaults to the rule name")
        form.addRow(field_label("Name"), self.name_edit)
        form.addRow(field_label("Extensions"), self.ext_edit)
        form.addRow(field_label("Target folder"), self.folder_edit)
        layout.addLayout(form)
        layout.addWidget(hint_label("Files whose extension matches are moved into the target folder "
                                    "inside the organised folder."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setProperty("variant", "primary")
        buttons.accepted.connect(self._try_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        (self.ext_edit if name else self.name_edit).setFocus()

    def values(self) -> tuple[str, str, list[str]]:
        extensions = [e.strip() for e in self.ext_edit.text().replace(";", ",").split(",") if e.strip()]
        return self.name_edit.text().strip(), self.folder_edit.text().strip(), extensions

    @Slot()
    def _try_accept(self) -> None:
        name, _folder, extensions = self.values()
        set_invalid(self.name_edit, not name)
        set_invalid(self.ext_edit, not extensions)
        if name and extensions:
            self.accept()


class OrganizerPage(QWidget):
    TITLE = "Folder Organizer"
    SUBTITLE = "Sort the files of a folder into sub-folders by rules, file category or date."

    # ---- intents -------------------------------------------------------------------
    folder_selected = Signal(str)
    back_requested = Signal()
    rule_save_requested = Signal(str, str, list)  # name, folder, extensions
    rule_delete_requested = Signal(str)
    add_to_batch_requested = Signal(str)
    preview_requested = Signal(dict)
    organize_requested = Signal(dict)
    undo_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rules: dict[str, dict] = {}
        self._build_ui()
        self._connect_widgets()

    # ==================================================================================
    # UI construction
    # ==================================================================================
    def _build_ui(self) -> None:
        # [ source folder | organise by ]
        # [          results           ]
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        vertical = QSplitter(Qt.Orientation.Vertical)
        vertical.setChildrenCollapsible(False)
        root.addWidget(vertical)

        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        top.addWidget(self._build_source_card())
        top.addWidget(self._build_strategy_card())
        top.setStretchFactor(0, 2)
        top.setStretchFactor(1, 3)
        top.setSizes([440, 740])

        vertical.addWidget(top)
        vertical.addWidget(self._build_results_card())
        vertical.setStretchFactor(0, 0)
        vertical.setStretchFactor(1, 1)
        vertical.setSizes([440, 380])
        self.splitter, self.right_splitter = top, vertical

    def _build_source_card(self) -> Card:
        card = Card("Source folder", "Double-click a folder in the tree to open it.")
        card.setMinimumWidth(380)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        self.back_button = QToolButton()
        self.back_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowBack))
        self.back_button.setToolTip("Back to the previous folder")
        self.back_button.setEnabled(False)
        self.recent_combo = QComboBox()
        self.recent_combo.setPlaceholderText("Recent folders")
        self.recent_combo.setToolTip("Recently used folders")
        self.recent_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.recent_combo.setMinimumContentsLength(10)
        self.browse_button = make_button("Browse…", "primary")
        nav.addWidget(self.back_button)
        nav.addWidget(self.recent_combo, 1)
        nav.addWidget(self.browse_button)
        card.body.addLayout(nav)

        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("Choose the folder to organise…")
        self.folder_edit.setToolTip("Press Enter to open a typed path")
        card.body.addWidget(self.folder_edit)

        self.fs_model = QFileSystemModel(self)
        self.fs_model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.AllDirs)
        self.fs_model.setReadOnly(True)
        self.tree = QTreeView()
        self.tree.setModel(self.fs_model)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setColumnHidden(2, True)  # "Type"
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setMinimumSectionSize(60)
        self.tree.setColumnWidth(1, 80)
        self.tree.setColumnWidth(3, 130)
        card.body.addWidget(self.tree, 1)

        home = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.HomeLocation)
        self._show_folder_in_tree(home)
        return card

    def _build_strategy_card(self) -> Card:
        card = Card("Organise by")
        self.strategy = SegmentedControl([("rules", "Custom rules"), ("category", "File category"), ("date", "Modified date")])
        card.body.addWidget(self.strategy)

        self.strategy_stack = QStackedWidget()
        self.strategy_stack.addWidget(self._build_rules_panel())
        self.strategy_stack.addWidget(self._build_category_panel())
        self.strategy_stack.addWidget(self._build_date_panel())
        card.body.addWidget(self.strategy_stack, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(field_label("If file exists"))
        self.conflict_combo = QComboBox()
        for key, label in CONFLICT_CHOICES:
            self.conflict_combo.addItem(label, key)
        self.conflict_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.conflict_combo.setToolTip("What to do when the target folder already contains a file with the same name")
        actions.addWidget(self.conflict_combo)
        self.hidden_check = QCheckBox("Hidden files")
        self.hidden_check.setToolTip("Also organise hidden files (names starting with a dot)")
        actions.addWidget(self.hidden_check)
        actions.addStretch(1)
        self.undo_button = make_button("Undo last run", "ghost", "Move the files of the last run back")
        self.undo_button.setEnabled(False)
        self.preview_button = make_button("Preview", "", "Show which files would be moved where - nothing is changed")
        self.organize_button = make_button("Organise files", "primary", "Move the files into their target folders")
        actions.addWidget(self.undo_button)
        actions.addWidget(self.preview_button)
        actions.addWidget(self.organize_button)
        card.body.addLayout(actions)
        return card

    def _build_rules_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.rules_combo = QComboBox()
        self.rules_combo.setMinimumWidth(180)
        self.add_rule_button = make_button("Add to batch", "primary")
        self.new_rule_button = make_button("New rule…", "ghost", "Create a new rule")
        self.edit_rule_button = make_button("Edit…", "ghost", "View or change the selected rule")
        self.rule_delete_button = make_button("Delete", "danger", "Delete the selected rule permanently")
        row.addWidget(field_label("Rule"))
        row.addWidget(self.rules_combo, 1)
        row.addWidget(self.add_rule_button)
        row.addWidget(self.new_rule_button)
        row.addWidget(self.edit_rule_button)
        row.addWidget(self.rule_delete_button)
        layout.addLayout(row)

        self.batch_table = QTableWidget(0, 3)
        self.batch_table.setHorizontalHeaderLabels(["Rule", "Extensions", "Target folder"])
        self.batch_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.batch_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.batch_table.setAlternatingRowColors(True)
        self.batch_table.setShowGrid(False)
        self.batch_table.verticalHeader().setVisible(False)
        self.batch_table.verticalHeader().setDefaultSectionSize(28)
        self.batch_table.horizontalHeader().setStretchLastSection(True)
        self.batch_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.batch_table.setMinimumHeight(120)
        self.batch_table.setToolTip("Rules are applied top to bottom; the first matching rule wins.")
        layout.addWidget(self.batch_table, 1)

        batch_buttons = QHBoxLayout()
        batch_hint = QLabel("Batch · first matching rule wins · double-click to edit · right-click to reorder")
        batch_hint.setObjectName("hint")
        batch_buttons.addWidget(batch_hint)
        batch_buttons.addStretch(1)
        self.remove_batch_button = make_button("Remove selected", "ghost")
        self.clear_batch_button = make_button("Clear", "ghost")
        batch_buttons.addWidget(self.remove_batch_button)
        batch_buttons.addWidget(self.clear_batch_button)
        layout.addLayout(batch_buttons)
        return panel

    def _build_category_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(hint_label(
            "Files are moved into folders such as Images, Documents, Spreadsheets, Presentations, Data, "
            "Archives, Audio, Video, Code, Executables and Logs, based on their extension."
        ))
        self.include_other_check = QCheckBox("Move files of unknown type into an \"Other\" folder")
        self.include_other_check.setChecked(True)
        layout.addWidget(self.include_other_check)
        layout.addStretch(1)
        return panel

    def _build_date_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.addWidget(field_label("Folder structure"))
        self.date_format_combo = QComboBox()
        row.addWidget(self.date_format_combo, 1)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(hint_label("Files are grouped by their last modification date."))
        layout.addStretch(1)
        return panel

    def _build_results_card(self) -> Card:
        card = Card()
        self.task_bar = TaskBar()
        card.body.addWidget(self.task_bar)
        self.results_tabs = QTabWidget()
        self.results_table = DataTablePanel(export_basename="organizer_results", show_size_toggle=False)
        self.log = LogPanel()
        table_wrap, log_wrap = QWidget(), QWidget()
        for wrap, widget in ((table_wrap, self.results_table), (log_wrap, self.log)):
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(10, 10, 10, 10)
            lay.addWidget(widget)
        self.results_tabs.addTab(table_wrap, "Files")
        self.results_tabs.addTab(log_wrap, "Log")
        card.body.addWidget(self.results_tabs, 1)
        return card

    def _connect_widgets(self) -> None:
        self.browse_button.clicked.connect(self._on_browse)
        self.back_button.clicked.connect(self.back_requested)
        self.recent_combo.activated.connect(self._on_recent_activated)
        self.folder_edit.returnPressed.connect(lambda: self.folder_selected.emit(self.folder_edit.text().strip()))
        self.tree.doubleClicked.connect(self._on_tree_double_clicked)

        self.strategy.current_changed.connect(self._on_strategy_changed)
        self.add_rule_button.clicked.connect(lambda: self.add_to_batch_requested.emit(self.current_rule()))
        self.new_rule_button.clicked.connect(lambda: self.open_rule_dialog(""))
        self.edit_rule_button.clicked.connect(lambda: self.open_rule_dialog(self.current_rule()))
        self.rule_delete_button.clicked.connect(lambda: self.rule_delete_requested.emit(self.current_rule()))
        self.remove_batch_button.clicked.connect(self.remove_selected_batch_row)
        self.clear_batch_button.clicked.connect(self.clear_batch)
        self.batch_table.customContextMenuRequested.connect(self._show_batch_menu)
        self.batch_table.doubleClicked.connect(self._edit_batch_rule)

        self.preview_button.clicked.connect(lambda: self.preview_requested.emit(self.collect_config()))
        self.organize_button.clicked.connect(lambda: self.organize_requested.emit(self.collect_config()))
        self.undo_button.clicked.connect(self.undo_requested)
        self.task_bar.cancel_clicked.connect(self.cancel_requested)

    # ==================================================================================
    # Gathering UI state
    # ==================================================================================
    def current_folder(self) -> str:
        return self.folder_edit.text().strip()

    def current_rule(self) -> str:
        text = self.rules_combo.currentText()
        return "" if self.rules_combo.currentIndex() <= 0 else text

    def batch_rules(self) -> list[dict]:
        rules = []
        for row in range(self.batch_table.rowCount()):
            data = self.batch_table.item(row, 0).data(Qt.ItemDataRole.UserRole) or {}
            rules.append({
                "rule_name": self.batch_table.item(row, 0).text(),
                "extensions": list(data.get("extensions", [])),
                "folder": data.get("folder", ""),
            })
        return rules

    def collect_config(self) -> dict:
        return {
            "source": self.current_folder(),
            "strategy": self.strategy.current_key(),
            "rules": self.batch_rules(),
            "include_other": self.include_other_check.isChecked(),
            "date_format": self.date_format_combo.currentData(),
            "conflict": self.conflict_combo.currentData(),
            "include_hidden": self.hidden_check.isChecked(),
        }

    # ==================================================================================
    # Internal handlers
    # ==================================================================================
    @Slot()
    def _on_browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select folder to organise", self.current_folder())
        if folder:
            self.folder_selected.emit(folder)

    @Slot(int)
    def _on_recent_activated(self, index: int) -> None:
        path = self.recent_combo.itemText(index)
        if path:
            self.folder_selected.emit(path)

    @Slot(QModelIndex)
    def _on_tree_double_clicked(self, index: QModelIndex) -> None:
        if self.fs_model.isDir(index):
            self.folder_selected.emit(self.fs_model.filePath(index))

    @Slot(str)
    def _on_strategy_changed(self, key: str) -> None:
        self.strategy_stack.setCurrentIndex({"rules": 0, "category": 1, "date": 2}[key])

    def open_rule_dialog(self, name: str) -> None:
        """Create (name == "") or edit a rule; emits rule_save_requested when confirmed."""
        data = self._rules.get(name, {}) if name else {}
        dialog = RuleDialog(name, data, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.rule_save_requested.emit(*dialog.values())

    @Slot(QPoint)
    def _show_batch_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        remove = menu.addAction("Remove selected")
        remove.setEnabled(self.batch_table.currentRow() >= 0)
        up = menu.addAction("Move up")
        down = menu.addAction("Move down")
        menu.addSeparator()
        clear = menu.addAction("Remove all")
        clear.setEnabled(self.batch_table.rowCount() > 0)
        chosen = menu.exec(self.batch_table.viewport().mapToGlobal(pos))
        if chosen is remove:
            self.remove_selected_batch_row()
        elif chosen is up:
            self._move_batch_row(-1)
        elif chosen is down:
            self._move_batch_row(1)
        elif chosen is clear:
            self.clear_batch()

    def _move_batch_row(self, delta: int) -> None:
        row = self.batch_table.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.batch_table.rowCount():
            return
        items = [self.batch_table.takeItem(row, c) for c in range(3)]
        others = [self.batch_table.takeItem(target, c) for c in range(3)]
        for c in range(3):
            self.batch_table.setItem(target, c, items[c])
            self.batch_table.setItem(row, c, others[c])
        self.batch_table.selectRow(target)

    @Slot(QModelIndex)
    def _edit_batch_rule(self, index: QModelIndex) -> None:
        self.open_rule_dialog(self.batch_table.item(index.row(), 0).text())

    def _show_folder_in_tree(self, path: str) -> None:
        self.fs_model.setRootPath(path)
        self.tree.setRootIndex(self.fs_model.index(path))

    # ==================================================================================
    # Public slots (driven by the controller)
    # ==================================================================================
    @Slot(str)
    def set_source_folder(self, path: str) -> None:
        self.folder_edit.setText(path)
        self._show_folder_in_tree(path)

    @Slot(bool)
    def set_back_enabled(self, enabled: bool) -> None:
        self.back_button.setEnabled(enabled)

    @Slot(list)
    def set_recent_folders(self, folders: list) -> None:
        self.recent_combo.clear()
        self.recent_combo.addItems([str(f) for f in folders])
        self.recent_combo.setCurrentIndex(0 if folders else -1)

    @Slot(dict)
    def set_rules(self, rules: dict) -> None:
        self._rules = dict(rules)
        current = self.rules_combo.currentText()
        self.rules_combo.clear()
        self.rules_combo.addItem(NO_RULE)
        self.rules_combo.addItems(sorted(rules.keys(), key=str.lower))
        index = self.rules_combo.findText(current)
        self.rules_combo.setCurrentIndex(max(0, index))

    def set_date_formats(self, formats: dict[str, str]) -> None:
        self.date_format_combo.clear()
        for label, fmt in formats.items():
            self.date_format_combo.addItem(label, fmt)

    def add_batch_rule(self, name: str, data: dict) -> bool:
        """Append a rule row; returns False (and does nothing) if it is already in the batch."""
        for row in range(self.batch_table.rowCount()):
            if self.batch_table.item(row, 0).text() == name:
                return False
        row = self.batch_table.rowCount()
        self.batch_table.insertRow(row)
        name_item = QTableWidgetItem(name)
        name_item.setData(Qt.ItemDataRole.UserRole, dict(data))
        folder = (data.get("folder") or "").strip() or name
        self.batch_table.setItem(row, 0, name_item)
        self.batch_table.setItem(row, 1, QTableWidgetItem(", ".join(data.get("extensions", []))))
        self.batch_table.setItem(row, 2, QTableWidgetItem(folder))
        self.batch_table.resizeColumnsToContents()
        self.batch_table.horizontalHeader().setStretchLastSection(True)
        return True

    def update_batch_rule(self, name: str, data: dict) -> None:
        """Refresh a batch row after its rule was edited and saved."""
        for row in range(self.batch_table.rowCount()):
            if self.batch_table.item(row, 0).text() == name:
                self.batch_table.item(row, 0).setData(Qt.ItemDataRole.UserRole, dict(data))
                self.batch_table.item(row, 1).setText(", ".join(data.get("extensions", [])))
                self.batch_table.item(row, 2).setText((data.get("folder") or "").strip() or name)

    def remove_batch_rule(self, name: str) -> None:
        for row in reversed(range(self.batch_table.rowCount())):
            if self.batch_table.item(row, 0).text() == name:
                self.batch_table.removeRow(row)

    @Slot()
    def remove_selected_batch_row(self) -> None:
        rows = sorted({i.row() for i in self.batch_table.selectedIndexes()}, reverse=True)
        for row in rows:
            self.batch_table.removeRow(row)

    @Slot()
    def clear_batch(self) -> None:
        self.batch_table.setRowCount(0)

    @Slot(bool)
    def set_undo_enabled(self, enabled: bool) -> None:
        self.undo_button.setEnabled(enabled)

    @Slot(bool)
    def set_busy(self, busy: bool) -> None:
        for widget in (self.preview_button, self.organize_button, self.browse_button, self.back_button,
                       self.recent_combo, self.folder_edit, self.strategy, self.new_rule_button,
                       self.edit_rule_button, self.rule_delete_button):
            widget.setEnabled(not busy)
        if busy:
            self.undo_button.setEnabled(False)
        self.results_table.set_export_enabled(not busy)
        self.task_bar.set_busy(busy)

    # ==================================================================================
    # Settings persistence
    # ==================================================================================
    def save_settings(self, settings: QSettings) -> None:
        settings.beginGroup("organizer.v2")
        settings.setValue("strategy", self.strategy.current_key())
        settings.setValue("conflict", self.conflict_combo.currentData())
        settings.setValue("includeHidden", self.hidden_check.isChecked())
        settings.setValue("includeOther", self.include_other_check.isChecked())
        settings.setValue("dateFormat", self.date_format_combo.currentIndex())
        settings.setValue("splitter", self.splitter.saveState())
        settings.setValue("rightSplitter", self.right_splitter.saveState())
        settings.endGroup()

    def restore_settings(self, settings: QSettings) -> None:
        settings.beginGroup("organizer.v2")
        self.strategy.set_current_key(str(settings.value("strategy", "rules")))
        index = self.conflict_combo.findData(settings.value("conflict", "rename"))
        self.conflict_combo.setCurrentIndex(max(0, index))
        self.hidden_check.setChecked(settings.value("includeHidden", False, type=bool))
        self.include_other_check.setChecked(settings.value("includeOther", True, type=bool))
        self.date_format_combo.setCurrentIndex(max(0, settings.value("dateFormat", 0, type=int)))
        for key, splitter in (("splitter", self.splitter), ("rightSplitter", self.right_splitter)):
            state = settings.value(key)
            if state:
                splitter.restoreState(state)
        settings.endGroup()
