"""Mark, for the installer, that the program is running.

At start the program creates a named Windows mutex (the name is
``release_facts.MUTEX_NAME``) and keeps its handle open for its whole
life. The installer and the uninstaller look for a mutex of that name
and ask the user to close the program first, so files are never
replaced under a running copy. Windows closes the handle, and the name
disappears, when the program exits, however it exits.

The handle is not inheritable, so no child process keeps the name alive
after the program ends. The mutex is never waited on or owned: only its
existence is the signal. If it cannot be created, the program runs
anyway; only the installer's warning is lost.
"""

from __future__ import annotations

import os

from streammedic.release_facts import MUTEX_NAME

# The mutex's handle, kept so the name exists until the program ends.
_mutex_handle: int | None = None


def _create_mutex(name: str) -> int:
    """Create (or open) the named mutex; return its handle, 0 on failure."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateMutexW
    create.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    # No security attributes: the handle is not inherited by children.
    # Not owned: a second copy of the program opens the same mutex.
    return create(None, False, name) or 0


def mark_running(create: object | None = None, name: str = MUTEX_NAME) -> bool:
    """Hold the running mutex until the program exits; never raises.

    Returns True when the mutex is held (also when it already was),
    False when it could not be created. ``create`` stands in for the
    Windows call in tests. ``name`` is the real name unless a test
    passes its own, so a test never meets a copy of the real program;
    nothing in the program passes it.
    """
    global _mutex_handle
    if _mutex_handle is not None:
        return True
    if create is None and os.name != "nt":
        return False
    try:
        handle = (create or _create_mutex)(name)
    except Exception:  # noqa: BLE001 - only the installer's hint is lost
        return False
    if not handle:
        return False
    _mutex_handle = handle
    return True


def is_marked() -> bool:
    """True once this program holds the running mutex."""
    return _mutex_handle is not None
