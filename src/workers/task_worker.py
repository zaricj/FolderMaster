"""
Background task execution for the GUI.

``TaskRunner`` runs one callable at a time on a dedicated ``QThread`` using the documented
worker-object pattern (``QObject.moveToThread``):

  * The callable receives a ``TaskContext`` as first argument. Its ``log``/``progress``
    callbacks emit Qt signals from the worker thread; because the receiver (the runner) lives
    in the GUI thread, Qt delivers them as *queued* connections - widgets are never touched
    from the worker thread.
  * Cancellation is cooperative via a ``threading.Event`` checked by the core functions.
  * The callable's return value is delivered with ``succeeded`` - also when it returned early
    after a cancel request (partial results), check ``cancel_requested`` if that matters.
  * ``shutdown()`` cancels and joins the thread, used when the main window closes.
"""
from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal, Slot

from src.core.task_context import TaskCancelled, TaskContext


class _Worker(QObject):
    progress = Signal(int, int)
    message = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str, str)  # message, traceback
    cancelled = Signal()
    done = Signal()

    def __init__(self, fn: Callable[..., Any], args: tuple, kwargs: dict, cancel_event: threading.Event) -> None:
        super().__init__()
        self._fn, self._args, self._kwargs = fn, args, kwargs
        self._cancel_event = cancel_event

    @Slot()
    def run(self) -> None:
        ctx = TaskContext(log=self.message.emit, progress=self.progress.emit, cancel_event=self._cancel_event)
        try:
            result = self._fn(ctx, *self._args, **self._kwargs)
        except TaskCancelled:
            self.cancelled.emit()
        except Exception as exc:  # report every failure to the GUI instead of killing the thread
            self.failed.emit(f"{type(exc).__name__}: {exc}", traceback.format_exc())
        else:
            self.succeeded.emit(result)
        finally:
            self.done.emit()


class TaskRunner(QObject):
    """Owns at most one running background task. Create one per page/feature."""

    started = Signal(str)  # task name
    progress = Signal(int, int)  # done, total (total == 0 -> indeterminate)
    message = Signal(str)
    succeeded = Signal(str, object)  # task name, result
    failed = Signal(str, str, str)  # task name, message, traceback
    cancelled = Signal(str)  # task name (raised TaskCancelled, no result)
    finished = Signal(str)  # always emitted last
    busy_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None
        self._worker: _Worker | None = None
        self._cancel_event = threading.Event()
        self._name = ""

    # -- state ----------------------------------------------------------------------
    @property
    def is_running(self) -> bool:
        return self._thread is not None

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    @property
    def task_name(self) -> str:
        return self._name

    # -- control --------------------------------------------------------------------
    def start(self, name: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> bool:
        """Run ``fn(ctx, *args, **kwargs)`` in the background. Returns False if already busy."""
        if self.is_running:
            return False
        self._name = name
        self._cancel_event = threading.Event()

        thread = QThread()
        thread.setObjectName(f"TaskRunner:{name}")
        worker = _Worker(fn, args, kwargs, self._cancel_event)
        worker.moveToThread(thread)

        # worker -> runner (queued: runner lives in the GUI thread)
        worker.progress.connect(self.progress)
        worker.message.connect(self.message)
        worker.succeeded.connect(self._on_succeeded)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(self._on_cancelled)

        # lifetime: run -> done -> quit thread's event loop -> finished -> join & release
        thread.started.connect(worker.run)
        worker.done.connect(thread.quit)
        thread.finished.connect(self._on_thread_finished)

        self._thread, self._worker = thread, worker
        self.busy_changed.emit(True)
        self.started.emit(name)
        thread.start()
        return True

    def cancel(self) -> None:
        self._cancel_event.set()

    def shutdown(self, timeout_ms: int = 30_000) -> bool:
        """Cancel and wait for the thread to end. Returns True when nothing is left running."""
        thread = self._thread
        if thread is None:
            return True
        self.cancel()
        thread.quit()
        return thread.wait(timeout_ms)

    # -- private slots (GUI thread) -------------------------------------------------
    @Slot(object)
    def _on_succeeded(self, result: object) -> None:
        self.succeeded.emit(self._name, result)

    @Slot(str, str)
    def _on_failed(self, message: str, tb: str) -> None:
        self.failed.emit(self._name, message, tb)

    @Slot()
    def _on_cancelled(self) -> None:
        self.cancelled.emit(self._name)

    @Slot()
    def _on_thread_finished(self) -> None:
        # QThread.finished is emitted just before the OS thread exits: join it, then release
        # the Python references (both objects are unparented, so this destroys them safely).
        if self._thread is not None:
            self._thread.wait()
        self._thread, self._worker = None, None
        name = self._name
        self.busy_changed.emit(False)
        self.finished.emit(name)
