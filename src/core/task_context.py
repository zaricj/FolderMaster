"""
Qt-free plumbing shared by long-running core operations.

Core functions accept a ``TaskContext`` so they can report progress, write log lines and react
to cancellation without knowing anything about Qt. The GUI worker (src/workers/task_worker.py)
builds a context whose callbacks emit Qt signals; scripts and tests can use the defaults.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable


class TaskCancelled(Exception):
    """Raised by ``TaskContext.raise_if_cancelled`` to unwind a cancelled operation."""


class TaskContext:
    """Progress/log/cancel hooks handed to core operations.

    Thread-safe: ``progress`` and ``log`` may be called from any thread; progress updates are
    throttled so a scan over 100k files doesn't flood the GUI event loop.
    """

    def __init__(
        self,
        log: Callable[[str], None] | None = None,
        progress: Callable[[int, int], None] | None = None,
        cancel_event: threading.Event | None = None,
        min_interval: float = 0.05,
    ) -> None:
        self._log = log or (lambda _msg: None)
        self._progress = progress or (lambda _done, _total: None)
        self.cancel_event = cancel_event or threading.Event()
        self._min_interval = min_interval
        self._last_emit = 0.0
        self._last_total = -1
        self._lock = threading.Lock()

    # -- logging --------------------------------------------------------------------
    def log(self, message: str) -> None:
        self._log(message)

    # -- progress -------------------------------------------------------------------
    def progress(self, done: int, total: int) -> None:
        """Report progress. ``total == 0`` means "unknown" (busy indicator)."""
        now = time.monotonic()
        with self._lock:
            final = total > 0 and done >= total
            if not final and total == self._last_total and now - self._last_emit < self._min_interval:
                return
            self._last_emit, self._last_total = now, total
        self._progress(done, total)

    # -- cancellation ---------------------------------------------------------------
    def cancel(self) -> None:
        self.cancel_event.set()

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def raise_if_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise TaskCancelled()
