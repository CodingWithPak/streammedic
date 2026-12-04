"""Children end with the program, through a Windows job object.

The outside review (round 2) found that a PowerShell process whose
creation outlasts both waits in ``children.py`` can outlive the window.
These tests start a real parent Python process that ties itself to a
job, starts a long-lived child and exits without waiting for it; the
child must be gone shortly after. A second parent does the same without
the job, to show the job is what ends the child.
"""

import os
import subprocess
import sys
import textwrap

import pytest

from streammedic import __main__ as entry
from streammedic import containment, running

windows_only = pytest.mark.skipif(os.name != "nt", reason="Windows only")

LIMIT = 30
CHILD_SECONDS = 60
GONE_WITHIN_MS = 5000
SYNCHRONIZE = 0x00100000
PROCESS_TERMINATE = 0x0001
WAIT_OBJECT_0 = 0

# The parent: tie (or not), check that a short child still runs to its
# end, start a long child, print its process id, wait for one line on
# its input, then exit without waiting for the child.
PARENT = textwrap.dedent("""
    import subprocess, sys
    from streammedic import containment
    tie = sys.argv[1] == "tie"
    tied = containment.tie_children_to_this_process() if tie else False
    short = subprocess.run([sys.executable, "-I", "-c", "print('ok')"],
                           capture_output=True, text=True, timeout=20)
    child = subprocess.Popen([sys.executable, "-I", "-c",
                              "import time; time.sleep(%d)"],
                             stdin=subprocess.DEVNULL)
    print(tied, short.returncode, short.stdout.strip(), child.pid, flush=True)
    sys.stdin.readline()
    """ % CHILD_SECONDS)


def _kernel32():
    import ctypes
    from ctypes import wintypes

    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    dll.OpenProcess.restype = wintypes.HANDLE
    dll.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    dll.WaitForSingleObject.restype = wintypes.DWORD
    dll.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    dll.CloseHandle.argtypes = [wintypes.HANDLE]
    return dll


def _run_parent(mode):
    """Run the parent; return (its first line, a handle to its child)."""
    kernel32 = _kernel32()
    parent = subprocess.Popen(
        [sys.executable, "-I", "-c", PARENT, mode],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        line = parent.stdout.readline().split()
        child_pid = int(line[-1])
        handle = kernel32.OpenProcess(
            SYNCHRONIZE | PROCESS_TERMINATE, False, child_pid
        )
        assert handle, "the child had already ended before it was checked"
        parent.stdin.write("\n")
        parent.stdin.flush()
        parent.wait(LIMIT)
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait(LIMIT)
        parent.stdin.close()
        parent.stdout.close()
    return line, handle


@windows_only
def test_a_child_ends_when_its_tied_parent_exits_without_waiting():
    kernel32 = _kernel32()
    line, handle = _run_parent("tie")
    try:
        assert line[:3] == ["True", "0", "ok"], line
        ended = kernel32.WaitForSingleObject(handle, GONE_WITHIN_MS)
        assert ended == WAIT_OBJECT_0, "the child outlived its parent"
    finally:
        kernel32.TerminateProcess(handle, 1)
        kernel32.CloseHandle(handle)


@windows_only
def test_without_the_job_the_child_outlives_its_parent():
    # The control: this is the orphan the job prevents.
    kernel32 = _kernel32()
    line, handle = _run_parent("none")
    try:
        assert line[:3] == ["False", "0", "ok"], line
        still_running = kernel32.WaitForSingleObject(handle, 1000)
        assert still_running != WAIT_OBJECT_0
    finally:
        kernel32.TerminateProcess(handle, 1)
        kernel32.WaitForSingleObject(handle, GONE_WITHIN_MS)
        kernel32.CloseHandle(handle)


# --- when the job cannot be set up -----------------------------------


class _FakeKernel32:
    def __init__(self, create=1, configure=True, assign=True):
        self._create = create
        self._configure = configure
        self._assign = assign
        self.closed = []

    def create_job(self, attributes, name):
        return self._create

    def set_information(self, job, kind, info, size):
        return self._configure

    def assign(self, job, process):
        return self._assign

    def current_process(self):
        return -1

    def close(self, job):
        self.closed.append(job)
        return True


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(containment, "_job_handle", None)


@pytest.mark.parametrize(
    "fake",
    [
        _FakeKernel32(create=0),
        _FakeKernel32(configure=False),
        _FakeKernel32(assign=False),
    ],
    ids=["no job", "limit refused", "already in a job that forbids it"],
)
def test_a_job_that_cannot_be_set_up_is_reported_not_raised(fresh, fake):
    assert containment.tie_children_to_this_process(fake) is False
    assert not containment.is_tied()
    if fake._create:
        assert fake.closed == [fake._create]


def test_a_failing_windows_call_is_not_raised(fresh):
    class Broken(_FakeKernel32):
        def create_job(self, attributes, name):
            raise OSError("no")

    assert containment.tie_children_to_this_process(Broken()) is False


def test_a_job_that_is_set_up_is_kept(fresh):
    fake = _FakeKernel32(create=42)
    assert containment.tie_children_to_this_process(fake) is True
    assert containment.is_tied()
    assert fake.closed == []
    # A second call keeps the same job.
    assert containment.tie_children_to_this_process(_FakeKernel32()) is True


# --- the program sets it up at start, in both modes ------------------


@pytest.mark.parametrize("argv", [["--text"], []], ids=["text", "window"])
@pytest.mark.parametrize("tied", [True, False], ids=["tied", "not tied"])
def test_start_ties_children_then_runs(monkeypatch, argv, tied):
    calls = []
    monkeypatch.setattr(
        containment,
        "tie_children_to_this_process",
        lambda: calls.append("tie") or tied,
    )
    monkeypatch.setattr(
        entry, "main", lambda argv=None: calls.append(("main", argv)) or 0
    )
    # The test process must not hold the program's running mutex.
    monkeypatch.setattr(running, "mark_running", lambda: True)
    assert entry.start(argv) == 0
    assert calls == ["tie", ("main", argv)]
