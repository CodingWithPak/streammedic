"""The program holds a named mutex while it runs, for the installer.

The process test starts the program's real start path in a child
process, with the window replaced by a wait, sees the mutex exist, ends
the program and sees the mutex gone. The child holds a name made up
for that one test, not the real name, so the result does not depend on
whether a real copy of the program (or another test run) is open on
this PC. No test asserts anything about the real name's state on this
PC: a copy of the program a person has open holds it for as long as it
likes.

A last test holds the real name in a helper process and runs this file
again. That inner run runs the last test too, so its own checks run
while the outer helper, standing in for an open copy of the program,
holds the real name for longer than the whole inner run.
"""

import ctypes
import os
import subprocess
import sys
import uuid
from ctypes import wintypes

import pytest

from streammedic import __main__ as cli
from streammedic import release_facts, running
from test_start_route import ROOT, clean_env

SYNCHRONIZE = 0x00100000
LIMIT = 30
# How deep the run of this file inside itself is: unset at the top,
# then 1, then 2. The run at depth 2 starts no further run.
NESTED = "STREAMMEDIC_INNER_RUNNING_TEST"
DEEPEST = 2
NESTED_LIMIT = 120

CHILD = """
import sys
sys.path.insert(0, sys.argv[1])
from streammedic import __main__ as cli

def wait_for_parent():
    print("running", flush=True)
    sys.stdin.readline()
    return 0

# Only the name differs from the real program: the real start path and the
# real Windows call run, but the mutex is named for this test alone.
import functools
from streammedic import running

running.mark_running = functools.partial(
    running.mark_running, name=sys.argv[2]
)
cli.open_window = wait_for_parent
sys.exit(cli.start([]))
"""


def mutex_exists(name: str) -> bool:
    """True when some process holds a mutex of this name.

    The name has no default: a test that asks about the real name says
    so, and only a test that can skip when a real copy holds it may.
    """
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
    return f"StreamMedic.Test.{uuid.uuid4().hex}"


def hold_real_name_helper() -> subprocess.Popen:
    """A process that holds the real mutex name until its input closes."""
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from streammedic import running; "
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
    """Hold the real name in a helper and run this whole file again.

    The inner run (depth 1) runs this test as well, with the outer
    helper holding the real name from before it starts until after it
    ends, as an open copy of the program would. Its own run of the
    file (depth 2) skips this test, so the runs stop there.
    """
    depth = int(os.environ.get(NESTED, "0"))
    if depth >= DEEPEST:
        pytest.skip("the deepest run; it starts no further run")
    helper = hold_real_name_helper()
    try:
        # The helper's own word that it holds the name; whether anything
        # else also holds it is not this test's business.
        assert helper.stdout.readline().strip() == "held"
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
            env={**clean_env(), NESTED: str(depth + 1)},
            capture_output=True,
            text=True,
            timeout=NESTED_LIMIT * (DEEPEST - depth),
        )
        assert done.returncode == 0, done.stdout + done.stderr
        assert "passed" in done.stdout
    finally:
        # The helper ends when its input closes; if it does not, it is
        # killed, so a failure here leaves no process behind.
        helper.stdin.close()
        try:
            helper.wait(timeout=10)
        except subprocess.TimeoutExpired:
            helper.kill()
            helper.wait(timeout=10)
        helper.stdout.close()
    assert helper.returncode == 0
