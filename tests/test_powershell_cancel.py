"""Cancelling a PowerShell run: the child is ended and the call returns."""

import subprocess
import sys
import threading
import time

from test_powershell import UTILITY, with_windows_folder

from streammedic import children, powershell
from streammedic.powershell import ProcessOutput

SLEEPER = [sys.executable, "-c", "import time; time.sleep(60)"]


class RecordingPopen(subprocess.Popen):
    """A Popen that remembers every child it started."""

    children = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        RecordingPopen.children.append(self)


def record_children(monkeypatch):
    RecordingPopen.children = []
    monkeypatch.setattr(children.subprocess, "Popen", RecordingPopen)
    return RecordingPopen.children


def set_after(seconds, event):
    """Set ``event`` after ``seconds``; the list gets the moment it was set."""
    moment = []

    def fire():
        moment.append(time.monotonic())
        event.set()

    threading.Timer(seconds, fire).start()
    return moment


# Seconds from the cancel until the call has returned with its child
# ended. Measured on a quiet PC once another child had run before: about
# 1.2 s inside Popen while Windows creates the process (the run cannot
# look at the cancel before it exists), then about 1.0 s while the venv's
# python.exe launcher ends the interpreter it started. Neither is the
# tool's own delay. A missed cancel takes the run's whole time limit
# (30 s), and the window waits up to 10 s when it closes.
CANCEL_SECONDS = 5.0


def measured(started, cancelled_at, record_property):
    """Seconds after the cancel, and both times as a message.

    Both times are recorded for the run (``--junitxml`` keeps them).
    """
    now = time.monotonic()
    total = round(now - started, 3)
    after = round(now - cancelled_at[0], 3) if cancelled_at else float("inf")
    record_property("total_seconds", total)
    record_property("after_cancel_seconds", after)
    return after, f"{total} s in all, {after} s after the cancel"


def test_cancel_during_a_run_ends_the_child_quickly(
    monkeypatch, record_property
):
    children = record_children(monkeypatch)
    stop = threading.Event()
    cancelled_at = set_after(0.3, stop)
    runner = powershell.cancellable_runner(stop.is_set)
    started = time.monotonic()
    out = runner(SLEEPER, 30)
    after, times = measured(started, cancelled_at, record_property)
    assert after < CANCEL_SECONDS, times
    assert out.cancelled and not out.timed_out
    assert len(children) == 1 and children[0].poll() is not None


def test_cancel_set_before_the_start_runs_nothing(monkeypatch):
    children = record_children(monkeypatch)
    out = powershell.cancellable_runner(lambda: True)(SLEEPER, 30)
    assert out.cancelled
    assert children == []


def test_finished_run_is_returned_whole():
    runner = powershell.cancellable_runner(lambda: False)
    out = runner([sys.executable, "-c", "print('[]')"], 20)
    assert out.exit_code == 0 and out.stdout.strip() == b"[]"
    assert not out.cancelled and not out.timed_out


def test_time_limit_still_ends_the_child(monkeypatch):
    children = record_children(monkeypatch)
    runner = powershell.cancellable_runner(lambda: False)
    started = time.monotonic()
    out = runner(SLEEPER, 0.4)
    assert out.timed_out and not out.cancelled
    assert time.monotonic() - started < 5
    assert children[0].poll() is not None


def test_cancelled_run_is_could_not_check(monkeypatch):
    with_windows_folder(monkeypatch)

    def runner(args, timeout, env=None):
        return ProcessOutput(None, b"", cancelled=True)

    result = powershell.run_json("Get-Date", 5, runner=runner, modules=UTILITY)
    assert not result.ok and "cancel" in result.reason.lower()


# --- ownership until the child is confirmed ended (finding 7) --------

# Seconds the fake start takes after the child exists, as when an
# antivirus scan holds up process creation.
SLOW_START = 1.2


class SlowStartPopen(RecordingPopen):
    """A Popen whose child exists before the call returns, slowly."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        time.sleep(SLOW_START)


def slow_children(monkeypatch):
    RecordingPopen.children = []
    monkeypatch.setattr(children.subprocess, "Popen", SlowStartPopen)
    return RecordingPopen.children


def test_end_children_waits_for_a_child_still_being_created(monkeypatch):
    made = slow_children(monkeypatch)
    stop = threading.Event()
    owner = children.ChildOwner(stop.is_set)
    runner = threading.Thread(target=owner.run, args=(SLEEPER, 30))
    runner.start()
    time.sleep(0.2)  # the child is being created now
    stop.set()
    started = time.monotonic()
    assert owner.end_children(10)
    assert time.monotonic() - started < SLOW_START + 2
    assert len(made) == 1 and made[0].poll() is not None
    runner.join(5)
    assert not children.busy()


def test_a_closed_owner_starts_nothing(monkeypatch):
    made = record_children(monkeypatch)
    owner = children.ChildOwner()
    assert owner.end_children(1)
    assert owner.run(SLEEPER, 30).cancelled
    assert made == []


def test_end_every_child_ends_the_children_of_every_owner(monkeypatch):
    made = record_children(monkeypatch)
    stop = threading.Event()
    owners = [children.ChildOwner(stop.is_set) for _ in range(2)]
    threads = [
        threading.Thread(target=owner.run, args=(SLEEPER, 30))
        for owner in owners
    ]
    for thread in threads:
        thread.start()
    assert wait_for(lambda: len(made) == 2)
    stop.set()
    assert children.end_every_child(5)
    assert all(child.poll() is not None for child in made)
    for thread in threads:
        thread.join(5)


def wait_for(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


# --- an output limit (verifier finding V3) ---------------------------

LOUD = [sys.executable, "-c", "import sys; sys.stdout.write('x' * 200000)"]


def test_output_past_the_limit_ends_the_child(monkeypatch):
    made = record_children(monkeypatch)
    out = children.ChildOwner().run(LOUD, 20, max_bytes=1000)
    assert out.too_large and out.stdout == b""
    assert made[0].poll() is not None


def test_output_within_the_limit_is_returned_whole():
    out = children.ChildOwner().run(LOUD, 20, max_bytes=300000)
    assert not out.too_large and out.stdout == b"x" * 200000


def test_too_much_output_is_could_not_check(monkeypatch):
    with_windows_folder(monkeypatch)

    def runner(args, timeout, env=None):
        return ProcessOutput(None, b"", too_large=True)

    result = powershell.run_json("Get-Date", 5, runner=runner, modules=UTILITY)
    assert not result.ok and "more output" in result.reason
