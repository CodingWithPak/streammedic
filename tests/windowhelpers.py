"""Helpers for the window tests: fake scans with invented names."""

import threading
import time

from builders import ok
from identities import HOME, win

from streammedic import scan
from streammedic.model import CheckResult, Finding, Severity
from streammedic.window import app
from PySide6.QtWidgets import QAbstractButton, QLabel


def pump(app_, seconds=0.0):
    """Let Qt deliver queued signals for a moment."""
    end = time.monotonic() + seconds
    app_.processEvents()
    while time.monotonic() < end:
        app_.processEvents()
        time.sleep(0.005)


def wait_until(app_, condition, seconds=3.0):
    """Process events until ``condition()`` is true or time runs out."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app_.processEvents()
        if condition():
            return True
        time.sleep(0.005)
    app_.processEvents()
    return bool(condition())


def finding(title="Example Part has a problem", severity=Severity.WARN, n=2):
    return Finding(
        severity=severity,
        title=title,
        found=f"Found about {title}.",
        means=f"What {title} means.",
        do=tuple(f"Step {i} for {title}." for i in range(1, n + 1)),
    )


def result(name, *findings, ok_line="All good here.", reason=None):
    if reason is not None:
        return CheckResult.could_not_check(name, reason)
    return CheckResult.from_findings(name, findings, ok_line)


NAMES = ("Crashes", "Services", "Devices", "Disk and memory")


def scan_of(results):
    """A finished Scan whose report holds exactly these results."""
    checks = tuple(
        scan.Check(res.name, lambda runner: ok([]), lambda a, r=res: r)
        for res in results
    )
    answers = tuple(ok([]) for _ in results)
    return scan.Scan(checks, answers)


def healthy():
    return scan_of([result(name) for name in NAMES])


def two_problems():
    return scan_of(
        [
            result(NAMES[0]),
            result(
                NAMES[1],
                finding("Example Service keeps stopping", Severity.BAD),
            ),
            result(NAMES[2], finding("Example Adapter has a driver problem")),
            result(NAMES[3]),
        ]
    )


def all_could_not():
    return scan_of(
        [result(name, reason=f"{name} was refused") for name in NAMES]
    )


def personal():
    """A scan whose full texts hold the invented person, PC and home path.

    Like a rule's finding, its own text is the tool's words only, and
    the finding with the names is kept in ``named``.
    """
    document = win(HOME, "Documents", "notes.txt")
    named = Finding(
        severity=Severity.WARN,
        title="Sync for sam keeps stopping",
        found=f"EXAMPLE-PC failed to open {document}.",
        means=f"The folder {HOME} could not be read.",
        do=(f"Sign in as sam on EXAMPLE-PC and open {HOME}.",),
    )
    own = Finding(
        severity=Severity.WARN,
        title="A service keeps stopping",
        found="A service failed 3 times in the last 30 days.",
        means="Windows runs this service in the background.",
        do=("Restart the PC.",),
        named=(named,),
    )
    return scan_of(
        [
            result(NAMES[0]),
            result(NAMES[1], own),
            result(NAMES[2]),
            result(NAMES[3]),
        ],
    )


class Scanner:
    """A fake scan function that counts its calls.

    With ``hold`` it waits until released or cancelled, so a test can
    look at the window mid-scan; it gives up after ``limit`` seconds so
    a broken test never hangs.
    """

    def __init__(self, finished, hold=False, limit=6.0):
        self.finished = finished
        self.calls = 0
        self.hold = hold
        self.limit = limit
        self.release = threading.Event()
        self.saw_cancel = threading.Event()

    def __call__(self, cancel):
        self.calls += 1
        if self.hold:
            end = time.monotonic() + self.limit
            while not (self.release.is_set() or cancel.is_set()):
                if time.monotonic() > end:
                    break
                time.sleep(0.005)
            if cancel.is_set():
                self.saw_cancel.set()
        if callable(self.finished):
            return self.finished()
        return self.finished


def texts(window):
    """Every text the window shows or could show."""
    found = [label.text() for label in window.findChildren(QLabel)]
    found += [b.text() for b in window.findChildren(QAbstractButton)]
    found += [window.windowTitle()]
    return found


def open_all(window):
    for row in window.checks.rows():
        row.set_open(True)


def start(qapp, scanner):
    """A window with a scan started, shown to nobody."""
    window = app.MainWindow(scanner)
    window.start_scan()
    return window
