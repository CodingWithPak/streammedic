"""The program holds a named mutex while it runs, for the installer.

The process test starts the program's real start path in a child
process, with the window replaced by a wait, sees the mutex exist, ends
the program and sees the mutex gone. It fails if a real copy of the
program is running at the same time, since that copy holds the name.
"""

import ctypes
import subprocess
import sys
from ctypes import wintypes

import pytest

from pchealth import __main__ as cli
from pchealth import release_facts, running
from test_start_route import ROOT, clean_env

SYNCHRONIZE = 0x00100000
LIMIT = 30

CHILD = """
import sys
sys.path.insert(0, sys.argv[1])
from pchealth import __main__ as cli

def wait_for_parent():
    print("running", flush=True)
    sys.stdin.readline()
    return 0

cli.open_window = wait_for_parent
sys.exit(cli.start([]))
"""


def mutex_exists(name: str = release_facts.MUTEX_NAME) -> bool:
    """True when some process holds a mutex of this name."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenMutexW.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    ]
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    handle = kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    if not handle:
        return False
    kernel32.CloseHandle(handle)
    return True


@pytest.fixture
def unmarked(monkeypatch):
    """Forget any mutex this test process already holds."""
    monkeypatch.setattr(running, "_mutex_handle", None)


def test_the_mutex_name_is_the_release_fact():
    assert running.MUTEX_NAME is release_facts.MUTEX_NAME


def test_the_mutex_is_created_with_the_release_name(unmarked):
    seen = []

    def create(name):
        seen.append(name)
        return 1234

    assert running.mark_running(create) is True
    assert seen == [release_facts.MUTEX_NAME]
    assert running.is_marked()
    # A second call keeps the first handle and creates nothing.
    assert running.mark_running(create) is True
    assert len(seen) == 1


def test_a_refused_mutex_does_not_stop_the_start(unmarked):
    assert running.mark_running(lambda _name: 0) is False
    assert not running.is_marked()


def test_a_failing_call_does_not_stop_the_start(unmarked):
    def broken(_name):
        raise OSError("refused")

    assert running.mark_running(broken) is False
    assert not running.is_marked()


@pytest.mark.parametrize("argv", [[], ["--text"], ["--help"]])
def test_every_start_marks_the_program_first(monkeypatch, argv):
    order = []
    monkeypatch.setattr(
        cli.containment,
        "tie_children_to_this_process",
        lambda: order.append("tie"),
    )
    monkeypatch.setattr(running, "mark_running", lambda: order.append("mark"))
    monkeypatch.setattr(cli, "main", lambda args: order.append(args) or 0)
    assert cli.start(argv) == 0
    assert order == ["tie", "mark", argv]


def test_the_running_program_holds_the_mutex_until_it_exits():
    assert not mutex_exists(), "another copy of the program is running"
    child = subprocess.Popen(
        [sys.executable, "-I", "-c", CHILD, str(ROOT / "src")],
        cwd=ROOT,
        env=clean_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout.readline().strip() == "running"
        assert mutex_exists()
        child.stdin.write("\n")
        child.stdin.flush()
        assert child.wait(timeout=LIMIT) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
        child.stdin.close()
        child.stdout.close()
    assert not mutex_exists()
