"""Print a report as plain text (``python -m streammedic --text``).

Text from Windows is never interpreted: every text is passed through
``sanitize`` so a log entry cannot move the cursor, clear the screen or
reorder what is shown. Unless asked otherwise, the report printed is a
report built here, every time, from the raw results:
only the tool's own words.
"""

from __future__ import annotations

import threading
import unicodedata
from collections.abc import Callable, Sequence

from streammedic import listing, messages, scan, verdict
from streammedic.model import (
    Finding,
    Report,
    ShownReport,
    ShownResult,
    Status,
    require_raw_report,
)

_INDENT = "  "
HIDING_FAILED = f"{verdict.HIDE_FAILED} {messages.HIDE_FAILED_HINT}"
# With hiding off nothing was being hidden, so the sentence says only
# that the scan could not finish, as the window does.
SHOWING_FAILED = f"{verdict.FAILED} {verdict.FAILED_LINE}"


def sanitize(text: str) -> str:
    """Make ``text`` safe to print: one line, no control characters."""
    kept = []
    for char in text:
        category = unicodedata.category(char)
        if char.isspace() or category in ("Zl", "Zp"):
            kept.append(" ")
        elif category[0] == "C":
            kept.append("?")
        else:
            kept.append(char)
    return "".join(kept)


def _finding_lines(item: Finding) -> list[str]:
    word = messages.severity_word(item.severity)
    lines = [
        f"{_INDENT}[{word}] {sanitize(item.title)}",
        f"{_INDENT * 2}Found: {sanitize(item.found)}",
        f"{_INDENT * 2}Means: {sanitize(item.means)}",
        f"{_INDENT * 2}{messages.STEPS_HEADING}:",
    ]
    for number, step in enumerate(item.do, start=1):
        lines.append(f"{_INDENT * 3}{number}. {sanitize(step)}")
    return lines


def _check_lines(result: ShownResult) -> list[str]:
    """One check's lines: the older-results words sit where
    ``verdict.of_check`` says, before the notes."""
    name = sanitize(result.name)
    hidden = verdict.of_check(result)
    if result.status is Status.COULD_NOT_CHECK:
        reason = messages.could_not_check(sanitize(result.reason))
        lines = [f"{name}: {reason}"]
    elif hidden.instead:
        lines = [f"{name}: {hidden.instead}"]
    elif not result.findings:
        lines = [f"{name}: {sanitize(result.ok_line)}"]
    else:
        lines = [f"{name}:"]
        for item in result.findings:
            lines += _finding_lines(item)
        if hidden.after:
            lines.append(f"{_INDENT}{hidden.after}")
    lines += [f"{_INDENT}Note: {sanitize(note)}" for note in result.notes]
    return lines


def _render(report: ShownReport) -> str:
    """The converted report as plain text, with controls removed."""
    words = verdict.of_report(report)
    lines = [
        f"Verdict: {verdict.light_word(words.lamp)}. "
        f"{words.sentence} {words.line}"
    ]
    for result in listing.ordered(report.results):
        lines.append("")
        lines += _check_lines(result)
    if report.dropped:
        lines += ["", messages.SHOW_ALL_HINT]
    return "\n".join(lines) + "\n"


def render_report(report: Report) -> str:
    """Render ``report``, hiding identifying details as it says.

    ``report`` must be the raw report the rules built; the text shown
    is built from it here, on every call. Anything else raises
    ``NotSafeError`` before anything is printed.
    """
    return _render(require_raw_report(report).shown())


def print_report(report: Report, write: Callable[[str], object]) -> int:
    """Write the report with ``write``; fail closed if building fails.

    The failure sentence names hiding only when hiding was on; anything
    that does not say it was off is treated as on.
    """
    try:
        text = render_report(report)
    except Exception:  # noqa: BLE001 - show nothing rather than leak
        showing = getattr(report, "hidden", True) is False
        write((SHOWING_FAILED if showing else HIDING_FAILED) + "\n")
        return 1
    write(text)
    return 0


def run(
    hidden: bool,
    write: Callable[[str], object],
    checks: Sequence[scan.Check] | None = None,
    cancel: threading.Event | None = None,
    show_all: bool = False,
) -> int:
    """Scan this PC and print the result. Exit code 0 when it ran.

    Unless ``show_all``, only recent results are printed (see
    ``scan.report_of``).
    """
    finished = scan.scan_pc(checks or scan.CHECKS, cancel)
    report = scan.report_of(finished, hidden, show_all=show_all)
    return print_report(report, write)
