"""Start child processes and own each one until it is confirmed ended.

A ``ChildOwner`` starts children for one caller. From the moment it
begins to create a child until that child has ended, the owner counts
it, so a caller that stops can wait for exactly its own children:
``end_children`` ends every live child at once and waits (with a limit)
only while a child is still being created. Starting a process can take
a while (an antivirus scan, a busy PC), and a child must not appear
after its caller has moved on.

``end_every_child`` does the same for every owner in the program; the
window calls it when it closes, so the program never exits while one of
its children may still run.

Output is read on a helper thread with a byte limit; a child that
writes more is ended.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

# How often a waiting run looks at its stop signal, in seconds.
POLL_SECONDS = 0.1
# The most bytes of output read from one child.
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
# How long to wait for the reading thread once the child has ended.
READER_SECONDS = 2.0
_CHUNK = 64 * 1024
_CREATE_NO_WINDOW = 0x08000000

# One lock guards every owner's counts, so a check of "anything still
# starting or alive?" sees all owners at one moment.
_LOCK = threading.Condition()
_BUSY_OWNERS: set[ChildOwner] = set()


@dataclass(frozen=True)
class ProcessOutput:
    """What a finished (or ended) child process left behind."""

    exit_code: int | None
    stdout: bytes
    timed_out: bool = False
    cancelled: bool = False
    too_large: bool = False


class _Reader(threading.Thread):
    """Reads a child's output, up to a limit."""

    def __init__(self, stream, limit: int):
        super().__init__(daemon=True)
        self._stream = stream
        self._limit = limit
        self._chunks: list[bytes] = []
        self._size = 0
        self.too_large = threading.Event()

    def run(self) -> None:
        try:
            while True:
                chunk = self._stream.read1(_CHUNK)
                if not chunk:
                    return
                self._size += len(chunk)
                if self._size > self._limit:
                    self.too_large.set()
                    return
                self._chunks.append(chunk)
        except (OSError, ValueError):
            return

    def data(self) -> bytes:
        return b"".join(self._chunks)


def _never() -> bool:
    return False


class ChildOwner:
    """Starts children for one caller and owns each until it has ended."""

    def __init__(self, should_stop: Callable[[], bool] = _never):
        """``should_stop()`` true means: start nothing, end what runs."""
        self._should_stop = should_stop
        self._children: set[subprocess.Popen] = set()
        self._starting = 0
        self._closed = False

    # --- bookkeeping (always under _LOCK) ----------------------------

    def _begin(self) -> bool:
        with _LOCK:
            if self._closed or self._should_stop():
                return False
            self._starting += 1
            _BUSY_OWNERS.add(self)
            return True

    def _started(self, child: subprocess.Popen | None) -> None:
        with _LOCK:
            self._starting -= 1
            if child is not None:
                self._children.add(child)
            self._forget_if_idle()
            _LOCK.notify_all()

    def _finished(self, child: subprocess.Popen) -> None:
        with _LOCK:
            self._children.discard(child)
            self._forget_if_idle()
            _LOCK.notify_all()

    def _forget_if_idle(self) -> None:
        if not self._starting and not self._children:
            _BUSY_OWNERS.discard(self)

    def _kill_live(self) -> None:
        for child in list(self._children):
            if child.poll() is None:
                try:
                    child.kill()
                except OSError:
                    pass

    def _all_ended(self) -> bool:
        return not self._starting and all(
            child.poll() is not None for child in self._children
        )

    # --- running -----------------------------------------------------

    def run(
        self,
        args: list[str],
        timeout: float,
        max_bytes: int = MAX_OUTPUT_BYTES,
        env: Mapping[str, str] | None = None,
    ) -> ProcessOutput:
        """Run ``args`` with a time limit and an output limit.

        The child is ended when the time runs out, when its output
        passes ``max_bytes`` or as soon as ``should_stop()`` is true. If
        it is already true, nothing is started. ``env`` is the child's
        environment; None passes this process's on.
        """
        if not self._begin():
            return ProcessOutput(None, b"", cancelled=True)
        try:
            child = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                creationflags=_CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except BaseException:
            self._started(None)
            raise
        self._started(child)
        try:
            return self._watch(child, timeout, max_bytes)
        finally:
            self._end(child)

    def _watch(
        self, child: subprocess.Popen, timeout: float, max_bytes: int
    ) -> ProcessOutput:
        reader = _Reader(child.stdout, max_bytes)
        reader.start()
        deadline = time.monotonic() + timeout
        while True:
            if self._closed or self._should_stop():
                child.kill()
                return ProcessOutput(None, b"", cancelled=True)
            if reader.too_large.is_set():
                child.kill()
                return ProcessOutput(None, b"", too_large=True)
            left = deadline - time.monotonic()
            if left <= 0:
                child.kill()
                return ProcessOutput(None, b"", timed_out=True)
            try:
                child.wait(timeout=min(POLL_SECONDS, left))
            except subprocess.TimeoutExpired:
                continue
            break
        reader.join(READER_SECONDS)
        if reader.too_large.is_set() or reader.is_alive():
            return ProcessOutput(None, b"", too_large=True)
        return ProcessOutput(child.returncode, reader.data())

    def _end(self, child: subprocess.Popen) -> None:
        """End ``child`` if it still runs, wait for it, then let it go."""
        try:
            if child.poll() is None:
                child.kill()
            child.wait()
        finally:
            if child.stdout is not None:
                try:
                    child.stdout.close()
                except OSError:
                    pass
            self._finished(child)

    # --- stopping ----------------------------------------------------

    def end_children(self, seconds: float) -> bool:
        """Start nothing more, end every live child, wait for the rest.

        Returns True once every child this owner began is confirmed
        ended; False if one was still being created after ``seconds``.
        """
        with _LOCK:
            self._closed = True
        return _end_owners(lambda: [self], seconds)


def end_every_child(seconds: float) -> bool:
    """End every child of every owner in this program; True when done."""
    return _end_owners(lambda: list(_BUSY_OWNERS), seconds)


def _end_owners(
    owners: Callable[[], list[ChildOwner]], seconds: float
) -> bool:
    deadline = time.monotonic() + seconds
    with _LOCK:
        while True:
            current = owners()
            for owner in current:
                owner._kill_live()
            if all(owner._all_ended() for owner in current):
                return True
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            _LOCK.wait(min(POLL_SECONDS, left))


def busy() -> bool:
    """True while any child of this program is starting or alive."""
    with _LOCK:
        return any(not owner._all_ended() for owner in _BUSY_OWNERS)
