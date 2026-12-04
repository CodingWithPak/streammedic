"""The program holds a named mutex while it runs, for the installer.

The process test starts the program's real start path in a child
process, with the window replaced by a wait, sees the mutex exist, ends
the program and sees the mutex gone. The child holds a name made up
for that one test, not the real name, so the result does not depend on
whether a real copy of the program (or another test run) is open on
this PC. A last test holds the real name in a helper process and shows
these tests still pass.
"""

import ctypes
import os
import subprocess
import sys
import uuid
from ctypes import wintypes

import pytest

from pchealth import __main__ as cli
from pchealth import release_facts, running
from test_start_route import ROOT, clean_env

SYNCHRONIZE = 0x00100000
LIMIT = 30
NESTED = "PCHEALTH_INNER_RUNNING_TEST"

CHILD = """
import sys
sys.path.insert(0, sys.argv[1])
from pchealth import __main__ as cli

def wait_for_parent():
    print("running", flush=True)
    sys.stdin.readline()
    return 0

# Only the name differs from the real program: the real start path and the
# real Windows call run, but the mutex is named for this test alone.
import functools
from pchealth import running

running.mark_running = functools.partial(
    running.mark_running, name=sys.argv[2]
)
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


def unique_name() -> str:
    """A mutex name only this test run uses."""
    return f"PCHealthCheck.Test.{uuid.uuid4().hex}"


def hold_real_name_helper() -> subprocess.Popen:
    """A process that holds the real mutex name until its input closes."""
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from pchealth import running; "
        "assert running._create_mutex(sys.argv[2]); "
        "print('held', flush=True); sys.stdin.read()"
    )
    return subprocess.Popen(
        [
            sys.executable,
            "-I",
            "-c",
            code,
            str(ROOT / "src"),
            release_facts.MUTEX_NAME,
        ],
        cwd=ROOT,
        env=clean_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )


def test_a_given_name_is_the_one_created(unmarked):
    seen = []
    assert running.mark_running(lambda n: seen.append(n) or 1, name="x.y")
    assert seen == ["x.y"]


def test_the_running_program_holds_the_mutex_until_it_exits():
    name = unique_name()
    assert not mutex_exists(name)
    child = subprocess.Popen(
        [sys.executable, "-I", "-c", CHILD, str(ROOT / "src"), name],
        cwd=ROOT,
        env=clean_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout.readline().strip() == "running"
        assert mutex_exists(name)
        child.stdin.write("\n")
        child.stdin.flush()
        assert child.wait(timeout=LIMIT) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
        child.stdin.close()
        child.stdout.close()
    assert not mutex_exists(name)


def test_a_copy_holding_the_real_name_does_not_disturb_these_tests():
    """Hold the real name in a helper and run the tests above again."""
    if os.environ.get(NESTED):
        pytest.skip("this is the inner run; it does not start another")
    helper = hold_real_name_helper()
    try:
        assert helper.stdout.readline().strip() == "held"
        assert mutex_exists()
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "tests/test_running.py",
            ],
            cwd=ROOT,
            env={**clean_env(), NESTED: "1"},
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        assert "passed" in done.stdout
        assert mutex_exists()
    finally:
        helper.stdin.close()
        helper.wait(timeout=10)
        helper.stdout.close()
    assert not mutex_exists()
