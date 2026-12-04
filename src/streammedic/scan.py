"""Run the collectors, then the rules, and return one Report.

``run`` returns the report with both texts; a view picks one. The
window needs to show the same scan with and without hiding, so the
work is split: ``collect_all`` asks Windows once, ``build_report`` turns
the answers into a report and can be called again.

One check failing, raising or overrunning its time gives that check
"could not check"; the others still run. A cancel signal (a
``threading.Event``) ends a running PowerShell child and returns
promptly.
"""

from __future__ import annotations

import dataclasses
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from streammedic import devicekind
from streammedic.lookback import RECENT_DAYS
from streammedic.model import (
    CheckResult,
    Note,
    Report,
    Status,
)
from streammedic.children import ChildOwner
from streammedic.powershell import CANCELLED, PsResult, Runner, could_not_check
from streammedic.collectors import crashes as crashes_collector
from streammedic.collectors import devices as devices_collector
from streammedic.collectors import disk_memory as disk_memory_collector
from streammedic.collectors import services as services_collector
from streammedic.rules import crashes, devices, disk_memory, services

# Each collector has its own limit (30 seconds); this one is the backstop.
CHECK_SECONDS = 40.0
# How often a waiting scan looks at the cancel signal.
POLL_SECONDS = 0.05
# How long a stopped check waits for a child that is still being
# created, so it can end it. A child already running is ended at once.
RELEASE_SECONDS = 10.0

# Added to a check whose query reached its entry limit. Reaching the
# limit does not prove that more entries exist, so the note says only
# what is known.
INCOMPLETE = Note.INCOMPLETE

TOO_LONG = "This check took too long"
FAILED = "This check failed unexpectedly"


@dataclass(frozen=True)
class Check:
    """One check: how to ask, how to judge, how to hide personal names."""

    name: str
    collect: Callable[[Runner | None], PsResult]
    evaluate: Callable[[PsResult], CheckResult]
    generalize: Callable[[PsResult], PsResult] | None = None


CHECKS = (
    Check(crashes.NAME, crashes_collector.collect, crashes.evaluate),
    Check(services.NAME, services_collector.collect, services.evaluate),
    Check(
        devices.NAME,
        devices_collector.collect,
        devices.evaluate,
        generalize=devicekind.generalize,
    ),
    Check(
        disk_memory.NAME, disk_memory_collector.collect, disk_memory.evaluate
    ),
)


def _collect_one(
    check: Check, cancel: threading.Event | None, seconds: float
) -> PsResult:
    """Run one collector on a worker thread, watching cancel and time.

    The collector's children belong to one ``ChildOwner``. However this
    returns (an answer, a cancel, the time limit or an interrupt), it
    first ends those children and waits until each is confirmed ended,
    including one that was still being created.
    """
    stop = threading.Event()
    done = threading.Event()
    holder: list[PsResult] = []

    def should_stop() -> bool:
        return stop.is_set() or (cancel is not None and cancel.is_set())

    owner = ChildOwner(should_stop)

    def work() -> None:
        try:
            answer = check.collect(owner.run)
            if not isinstance(answer, PsResult):
                answer = could_not_check(FAILED)
            holder.append(answer)
        except Exception:  # noqa: BLE001 - never show the error's text
            holder.append(could_not_check(FAILED))
        finally:
            done.set()

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    deadline = time.monotonic() + seconds
    try:
        while not done.wait(POLL_SECONDS):
            if cancel is not None and cancel.is_set():
                return could_not_check(CANCELLED)
            if time.monotonic() > deadline:
                return could_not_check(TOO_LONG)
        return holder[0] if holder else could_not_check(FAILED)
    finally:
        stop.set()
        owner.end_children(RELEASE_SECONDS)


def collect_all(
    checks: Sequence[Check] = CHECKS,
    cancel: threading.Event | None = None,
    check_seconds: float = CHECK_SECONDS,
) -> tuple[PsResult, ...]:
    """Ask Windows each check's question, one after the other."""
    answers = []
    for check in checks:
        if cancel is not None and cancel.is_set():
            answers.append(could_not_check(CANCELLED))
        else:
            answers.append(_collect_one(check, cancel, check_seconds))
    return tuple(answers)


def build_report(
    checks: Sequence[Check],
    collected: Sequence[PsResult],
    hidden: bool = True,
) -> Report:
    """Apply each check's rules to its answer and build the report.

    ``hidden`` is the one place the hiding choice is made: it cuts
    records down before the rules run, and the report keeps it for the
    views (``Report.shown``).
    """
    results = []
    for check, answer in zip(checks, collected):
        try:
            if hidden and check.generalize is not None:
                answer = check.generalize(answer)
            result = check.evaluate(answer)
            if (
                answer.incomplete
                and result.status is not Status.COULD_NOT_CHECK
            ):
                result = result.with_note(INCOMPLETE)
            results.append(result)
        except Exception:  # noqa: BLE001 - never show the error's text
            results.append(CheckResult.could_not_check(check.name, FAILED))
    return Report(tuple(results), hidden)


def run(
    checks: Sequence[Check] = CHECKS,
    cancel: threading.Event | None = None,
    hidden: bool = True,
    check_seconds: float = CHECK_SECONDS,
) -> Report:
    """Run every check and return the report with both texts."""
    collected = collect_all(checks, cancel, check_seconds)
    return build_report(checks, collected, hidden)


@dataclass(frozen=True)
class Scan:
    """What one pass over the PC found, kept so it can be shown again.

    Holds the raw answers, so the display can build the report with
    or without hiding without asking Windows a second time. ``taken``
    is when the scan began, in UTC; with no time nothing is left out
    as older.
    """

    checks: tuple[Check, ...]
    answers: tuple[PsResult, ...]
    taken: datetime | None = None


def utc_now() -> datetime:
    """The real clock, in UTC: the one place a scan's time is read."""
    return datetime.now(timezone.utc)


def scan_pc(
    checks: Sequence[Check] = CHECKS,
    cancel: threading.Event | None = None,
    now: Callable[[], datetime] | None = None,
) -> Scan:
    """Ask Windows every check's question once and keep the answers.

    The time is read from ``now`` (the real clock when not given) once,
    before the first check is asked.
    """
    taken = (now or utc_now)()
    answers = collect_all(checks, cancel)
    return Scan(tuple(checks), answers, taken)


def cutoff(taken: datetime | None, show_all: bool) -> datetime | None:
    """The time before which findings are left out, or None for all."""
    if show_all or taken is None:
        return None
    return taken - timedelta(days=RECENT_DAYS)


def report_of(
    finished: Scan, hidden: bool = True, show_all: bool = False
) -> Report:
    """Build the raw report from a finished scan; no new scan.

    A view converts it itself (``Report.shown``) before anything is
    shown, hiding as ``hidden`` says. This is the one place the choice
    to show only recent results is made: unless ``show_all``, findings
    older than ``RECENT_DAYS`` before the scan are left out.
    """
    report = build_report(finished.checks, finished.answers, hidden)
    return dataclasses.replace(report, since=cutoff(finished.taken, show_all))
