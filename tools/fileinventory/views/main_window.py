from PySide6.QtCore import QSettings, QThread
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QLineEdit, QMainWindow, QMessageBox
import pandas as pd

from models.pandas_model import PandasTableModel
from ui.ui_main_window import Ui_MainWindow
from workers.file_worker import FileWorker
from workers.generic_worker import GenericWorker

from core.exporter import export_to_csv, export_to_excel

# ----------------------------
# Window State Preservation
# ----------------------------

def save_window_state(window: QMainWindow, settings: QSettings) -> None:
    settings.setValue("geometry", window.saveGeometry())
    settings.setValue("windowState", window.saveState())


def restore_window_state(window: QMainWindow, settings: QSettings) -> None:
    geometry = settings.value("geometry")
    if geometry:
        window.restoreGeometry(geometry)
    state = settings.value("windowState")
    if state:
        window.restoreState(state)

    screen = QGuiApplication.primaryScreen()
    if not screen:
        return

    available = screen.availableGeometry()
    win_geom = window.frameGeometry()

    if not available.contains(win_geom, proper=False):
        window.resize(
            min(win_geom.width(), available.width()),
            min(win_geom.height(), available.height()),
        )
        window.move(
            max(
                available.left(),
                min(win_geom.left(), available.right() - window.width()),
            ),
            max(
                available.top(),
                min(win_geom.top(), available.bottom() - window.height()),
            ),
        )


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        self.settings = QSettings("Jovan", "FileInventory")
        restore_window_state(self, self.settings)

        # 1. Initialize Table Model & View
        self.table_model = PandasTableModel()
        self.ui.table_view.setModel(self.table_model)

        # 2. Thread Tracking
        self.worker_thread = None
        self.worker = None

        # 3. Connect UI Signal Slots
        self.ui.button_visualise.clicked.connect(self.start_async_data_loading)
        self.ui.button_browse.clicked.connect(
            lambda: self.browse_folder_path(self.ui.line_edit_source_directory)
        )
        self.ui.button_export_data.clicked.connect(self.on_export_data)

    def start_async_data_loading(self) -> None:
        """Instantiates worker and moves it to a background QThread."""
        # Safe check: if pointer exists, thread is alive
        if self.worker_thread is not None:
            return

        source_dir = self.ui.line_edit_source_directory.text().strip()
        file_filter = self.ui.line_edit_file_filter.text().strip()
        recursive = self.ui.checkBox.isChecked()

        if not source_dir:
            QMessageBox.warning(self, "Input Error", "Please select a target directory first.")
            return

        self.set_ui_enabled(False)
        self.ui.progress_bar.setValue(0)

        # Initialize thread and worker instances
        self.worker_thread = QThread()
        self.worker = FileWorker(source_dir, recursive, file_filter)
        self.worker.moveToThread(self.worker_thread)

        # Connect Worker Signals
        self.worker_thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.ui.progress_bar.setValue)
        self.worker.finished.connect(self.on_data_loaded)
        self.worker.error.connect(self.on_worker_error)

        # Cleanup & Thread Lifetime Loop
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        
        # Reset Python attribute once C++ object is destroyed
        self.worker_thread.destroyed.connect(self._reset_thread_reference)

        self.worker_thread.start()

    def _reset_thread_reference(self) -> None:
        """Reset internal pointer once underlying C++ thread is freed."""
        self.worker_thread = None
        self.worker = None

    def on_data_loaded(self, df: pd.DataFrame) -> None:
        """Slot executed on main GUI thread when processing completes."""
        self.table_model.update_data(df)
        self.set_ui_enabled(True)
        self.ui.progress_bar.setValue(100)

    def on_worker_error(self, message: str) -> None:
        """Slot executed on worker error."""
        self.set_ui_enabled(True)
        QMessageBox.critical(self, "Execution Error", message)
        
    def on_export_data(self) -> None:
        if self.worker_thread is not None:
            print(self.worker_thread.__str__())
            return  # Prevent concurrent operations

        dataframe = self._get_current_dataframe()
        if dataframe is None or dataframe.empty:
            QMessageBox.warning(self, "Export", "No data to export.")
            return

        csv_checked = self.ui.radio_button_csv.isChecked()
        excel_checked = self.ui.radio_button_excel.isChecked()

        if not csv_checked and not excel_checked:
            QMessageBox.warning(self, "Export", "Please select CSV or Excel.")
            return

        # 1. Resolve path BEFORE creating thread resources
        if csv_checked:
            save_as_path = self.browse_save_file_as_helper(
                dialog_message="Save CSV file",
                file_extension_filter="CSV File (*.csv)",
                statusbar_widget=self.ui.statusbar,
            )
            if not save_as_path:
                return
            target_fn, extra_args = export_to_csv, (";",)
        else:
            save_as_path = self.browse_save_file_as_helper(
                dialog_message="Save Excel file",
                file_extension_filter="Excel File (*.xlsx)",
                statusbar_widget=self.ui.statusbar,
            )
            if not save_as_path:
                return
            target_fn, extra_args = export_to_excel, ()

        self.ui.button_export_data.setEnabled(False)

        # 2. Instantiate QThread and QObject Worker
        self.worker_thread = QThread()
        self.worker = GenericWorker(target_fn, dataframe.copy(), save_as_path, *extra_args)
        self.worker.moveToThread(self.worker_thread)

        # 3. Connect Execution and Signals
        self.worker_thread.started.connect(self.worker.run)
        self.worker.result.connect(self.on_export_success)
        self.worker.error.connect(self.on_worker_error)

        # 4. Lifecycle & Tear-down Sequence
        self.worker.finished.connect(self.on_export_finished)
        self.worker.finished.connect(self.worker_thread.quit)       # Stop event loop
        self.worker.finished.connect(self.worker.deleteLater)        # Delete worker object
        self.worker_thread.finished.connect(self.worker_thread.deleteLater) # Delete thread object
        self.worker_thread.finished.connect(self._reset_thread_reference)   # Clear Python references

        self.worker_thread.start()

    def on_export_success(self, output_path: object) -> None:
        self.ui.statusbar.showMessage(f"Export completed: {output_path}", 10000)

    def on_export_finished(self) -> None:
        self.ui.button_export_data.setEnabled(True)
        self._active_worker = None
        
    def _get_current_dataframe(self) -> pd.DataFrame | None:
        model = self.ui.table_view.model()
        if not isinstance(model, PandasTableModel):
            return None
        return model._data

    def set_ui_enabled(self, enabled: bool) -> None:
        """Locks UI during thread processing to prevent race conditions."""
        self.ui.button_visualise.setEnabled(enabled)
        self.ui.button_browse.setEnabled(enabled)
        self.ui.line_edit_source_directory.setEnabled(enabled)
        self.ui.line_edit_file_filter.setEnabled(enabled)

    def browse_folder_path(self, line_edit: QLineEdit) -> None:
        default_folder = line_edit.text().strip()
        folder_path = QFileDialog.getExistingDirectory(
            self,
            caption="Select Folder",
            dir=default_folder if default_folder else "",
            options=QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks,
        )
        if folder_path:
            line_edit.setText(folder_path)
            
    def browse_save_file_as_helper(
        self,
        dialog_message: str,
        file_extension_filter: str,
        statusbar_widget=None,
    ) -> str | None:
        """Opens a file dialog to select an export path and handles validation.

        Args:
            dialog_message: Title for the file dialog window.
            file_extension_filter: File type filter string (e.g. "CSV File (*.csv)").
            statusbar_widget: Optional statusbar to display feedback messages.

        Returns:
            The selected file path as a string, or None if cancelled.
        """
        # Set default directory to home directory or current working directory
        default_dir = ""

        save_path, _ = QFileDialog.getSaveFileName(
            self,
            caption=dialog_message,
            dir=default_dir,
            filter=file_extension_filter,
        )

        if not save_path:
            if statusbar_widget:
                statusbar_widget.showMessage("Export cancelled by user.", 5000)
            return None

        if statusbar_widget:
            statusbar_widget.showMessage(f"Selected export destination: {save_path}", 5000)

        return save_path

    def closeEvent(self, event) -> None:
        """Persists window geometry and cleanly terminates active background threads."""
        save_window_state(self, self.settings)

        if self.worker_thread is not None and self.worker_thread.isRunning():
            self.worker_thread.quit()
            self.worker_thread.wait()

        event.accept()