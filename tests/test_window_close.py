"""Closing the window, at any moment, ends everything."""

import subprocess
import sys
import threading
import time

import pytest
import windowhelpers as h
from builders import ok
from streammedic import children, scan
from streammedic.window import app, workingmark

from test_powershell_cancel import SLEEPER, SLOW_START, slow_children
from test_start_route import ROOT, clean_env


@pytest.fixture
def open_window(qapp):
    made = []

    def build(scanner):
        window = app.MainWindow(scanner)
        made.append((window, scanner))
        window.start_scan()
        return window

    yield build
    for window, scanner in made:
        scanner.release.set()
        window.close()
        h.pump(qapp)


def test_closing_mid_scan_cancels_it_and_the_worker_ends_in_two_seconds(
    qapp, open_window
):
    scanner = h.Scanner(h.healthy(), hold=True)
    window = open_window(scanner)
    assert h.wait_until(qapp, lambda: scanner.calls == 1)
    assert window.worker.is_running()
    started = time.monotonic()
    window.close()
    took = time.monotonic() - started
    assert scanner.saw_cancel.is_set()
    assert not window.worker.is_running()
    assert took < 2.0


def test_closing_mid_scan_stops_the_mark_and_shows_no_late_result(
    qapp, open_window, monkeypatch
):
    monkeypatch.setattr(workingmark, "motion_allowed", lambda: True)
    scanner = h.Scanner(h.healthy(), hold=True)
    window = open_window(scanner)
    h.pump(qapp, 0.05)
    assert window.mark.is_moving()
    window.close()
    assert not window.mark.is_moving()
    scanner.release.set()
    h.pump(qapp, 0.1)
    assert window.checks.bands == []  # nothing drawn after closing


def test_closing_after_a_finished_scan_leaves_no_thread_or_timer(
    qapp, open_window
):
    scanner = h.Scanner(h.two_problems())
    window = open_window(scanner)
    assert h.wait_until(qapp, lambda: not window.is_scanning())
    before = threading.active_count()
    window.close()
    assert not window.worker.is_running()
    assert not window.mark.is_moving()
    assert threading.active_count() <= before


def test_scan_again_does_nothing_once_the_window_is_closed(qapp, open_window):
    scanner = h.Scanner(h.healthy())
    window = open_window(scanner)
    assert h.wait_until(qapp, lambda: not window.is_scanning())
    window.close()
    window.start_scan()
    h.pump(qapp, 0.05)
    assert scanner.calls == 1


def test_a_cancelled_scan_never_reports_back(qapp, open_window):
    scanner = h.Scanner(h.healthy(), hold=True)
    window = open_window(scanner)
    assert h.wait_until(qapp, lambda: scanner.calls == 1)
    seen = []
    window.worker.finished.connect(lambda *args: seen.append(args))
    window.worker.cancel_and_wait(2.0)
    h.pump(qapp, 0.1)
    assert seen == []


CHILD = """
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QTimer
from streammedic.window import app

def slow(cancel):
    cancel.wait(30)
    raise RuntimeError("cancelled")

qapp = app.make_application(["child"])
window = app.MainWindow(slow)
window.show()
window.start_scan()
QTimer.singleShot(400, window.close)
sys.exit(qapp.exec())
"""


def test_the_process_exits_when_the_window_is_closed_mid_scan():
    started = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-I", "-c", CHILD],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert done.returncode == 0, done.stderr
    assert time.monotonic() - started < 20


# --- a child still being created when the window closes (finding 7) --


def test_review_7_closing_while_a_child_is_created_ends_it_first(
    qapp, monkeypatch
):
    made = slow_children(monkeypatch)
    entered = threading.Event()

    def collect(runner):
        entered.set()
        runner(SLEEPER, 60)
        return ok([])

    checks = (scan.Check("Slow", collect, lambda answer: None),)
    window = app.MainWindow(lambda cancel: scan.scan_pc(checks, cancel))
    window.start_scan()
    assert h.wait_until(qapp, entered.is_set)
    time.sleep(0.2)  # inside the slow start now
    started = time.monotonic()
    window.close()
    assert len(made) == 1 and made[0].poll() is not None
    assert not children.busy()
    assert time.monotonic() - started < SLOW_START + 3


SLOW_CHILD = """
import os, subprocess, sys, threading, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QTimer
from streammedic import scan
from streammedic.powershell import PsResult
from streammedic.window import app

marker = sys.argv[1]
real = subprocess.Popen

class SlowStart(real):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        time.sleep(1.5)

subprocess.Popen = SlowStart
late = [sys.executable, "-I", "-c",
        "import sys, time; time.sleep(2.5); open(sys.argv[1], 'w').close()",
        marker]

def collect(runner):
    runner(late, 60)
    return PsResult(ok=True)

checks = (scan.Check("Slow", collect, lambda answer: None),)
qapp = app.make_application(["child"])
window = app.MainWindow(lambda cancel: scan.scan_pc(checks, cancel))
window.show()
window.start_scan()
QTimer.singleShot(300, window.close)
sys.exit(qapp.exec())
"""


def test_review_7_the_process_leaves_no_child_behind(tmp_path):
    marker = tmp_path / "child-outlived-the-window"
    done = subprocess.run(
        [sys.executable, "-I", "-c", SLOW_CHILD, str(marker)],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert done.returncode == 0, done.stderr
    time.sleep(3.5)  # a child left running would write the marker now
    assert not marker.exists()
