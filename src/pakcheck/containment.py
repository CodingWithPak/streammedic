"""Tie every child process to this program's life, through Windows.

``children.py`` ends each PowerShell process and waits for it, but a
wait has a limit: a process that Windows is still creating when the
limit runs out could outlive the program. So, at start, the program puts
itself in a Windows job object whose limit ends every process in the job
when the last handle to the job closes. Children join the job of the
process that creates them, so any child, including one still being
created, ends when this program exits, however it exits.

The handle is kept open for the whole life of the program and never
handed to a child; Windows closes it when the program ends.

If the job cannot be set up (not Windows, or a job the program is
already in forbids it), the program still runs and the waits in
``children.py`` remain the only guard.
"""

from __future__ import annotations

import os

# JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, and the information class for
# JOBOBJECT_EXTENDED_LIMIT_INFORMATION (winnt.h).
KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMIT_INFORMATION = 9

# The job's handle, kept so it stays open until the program ends.
_job_handle: int | None = None


def _structures():
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [
            (name, ctypes.c_uint64)
            for name in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    return ExtendedLimits


class _Kernel32:
    """The four Windows calls this module makes, typed for ctypes."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        self.create_job = dll.CreateJobObjectW
        self.create_job.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self.create_job.restype = wintypes.HANDLE
        self.set_information = dll.SetInformationJobObject
        self.set_information.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        self.set_information.restype = wintypes.BOOL
        self.assign = dll.AssignProcessToJobObject
        self.assign.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.assign.restype = wintypes.BOOL
        self.current_process = dll.GetCurrentProcess
        self.current_process.argtypes = []
        self.current_process.restype = wintypes.HANDLE
        self.close = dll.CloseHandle
        self.close.argtypes = [wintypes.HANDLE]
        self.close.restype = wintypes.BOOL


def tie_children_to_this_process(kernel32: object | None = None) -> bool:
    """Put this program in a job that ends its children when it exits.

    Returns True when the job is in place (also when it already was),
    False when it could not be set up; nothing is raised either way.
    ``kernel32`` stands in for the Windows calls in tests.
    """
    if _job_handle is not None:
        return True
    if kernel32 is None and os.name != "nt":
        return False
    try:
        return _set_up(kernel32 or _Kernel32())
    except Exception:  # noqa: BLE001 - the waits remain the guard
        return False


def _set_up(kernel32) -> bool:
    import ctypes

    global _job_handle
    job = kernel32.create_job(None, None)
    if not job:
        return False
    limits = _structures()()
    limits.BasicLimitInformation.LimitFlags = KILL_ON_JOB_CLOSE
    configured = kernel32.set_information(
        job,
        _EXTENDED_LIMIT_INFORMATION,
        ctypes.byref(limits),
        ctypes.sizeof(limits),
    )
    if configured and kernel32.assign(job, kernel32.current_process()):
        _job_handle = job
        return True
    kernel32.close(job)
    return False


def is_tied() -> bool:
    """True once this program is in its own job."""
    return _job_handle is not None
