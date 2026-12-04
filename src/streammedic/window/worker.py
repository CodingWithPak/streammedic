"""Runs one scan off the window's thread, and can end it.

The scan itself lives in ``streammedic.scan``; this class only starts it on
a thread of its own, hands the finished scan back to the window through
a signal, and cancels it on request. A scan that raises is reported as
a failed one (``None``), never with the error's text.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from streammedic.scan import Scan

ScanFunction = Callable[[threading.Event], Scan]


class ScanWorker(QObject):
    """One scan at a time on a thread of its own."""

    finished = Signal(int, object)  # the scan's number, a Scan or None

    def __init__(self, scan_function: ScanFunction, parent=None):
        """Remember how to scan; nothing starts yet."""
        super().__init__(parent)
        self._scan = scan_function
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    def is_running(self) -> bool:
        """True while a scan's thread is alive."""
        return self._thread is not None and self._thread.is_alive()

    def start(self, number: int) -> bool:
        """Start scan ``number``; False if one is already running."""
        if self.is_running():
            return False
        self._cancel = threading.Event()
        cancel = self._cancel
        self._thread = threading.Thread(
            target=self._work, args=(number, cancel), daemon=True
        )
        self._thread.start()
        return True

    def _work(self, number: int, cancel: threading.Event) -> None:
        try:
            result = self._scan(cancel)
        except Exception:  # noqa: BLE001 - never show the error's text
            result = None
        if not cancel.is_set():
            self.finished.emit(number, result)

    def cancel_and_wait(self, seconds: float) -> bool:
        """Cancel the scan and wait for its thread; True if it ended."""
        self._cancel.set()
        thread = self._thread
        if thread is not None:
            thread.join(seconds)
        return not self.is_running()
