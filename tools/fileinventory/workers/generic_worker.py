import sys
import traceback
from PySide6.QtCore import QObject, Signal, Slot

class GenericWorker(QObject):
    """Reusable QObject worker for offloading function execution to a QThread."""
    finished = Signal()
    result = Signal(object)
    error = Signal(tuple)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    @Slot()
    def run(self) -> None:
        try:
            res = self.fn(*self.args, **self.kwargs)
            self.result.emit(res)
        except Exception:
            exctype, value = sys.exc_info()[:2]
            self.error.emit((exctype, value, traceback.format_exc()))
        finally:
            self.finished.emit()