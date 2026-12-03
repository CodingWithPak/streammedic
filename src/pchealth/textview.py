"""Print a report as plain text (``python -m pchealth --text``).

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

from pchealth import scan, verdict
from pchealth.model import (
    Finding,
    NotSafeError,
    Report,
    ShownReport,
    ShownResult,
    Status,
)

_SEVERITY_WORDS = {0: "OK", 1: "Warning", 2: "Problem"}
_INDENT = "  "
HIDING_FAILED = (
    "Could not hide identifying details, so nothing is shown. "
    "Run again, or use --show-identifying on a private screen."
)
# Owned here because it names this view's own option.
SHOW_ALL_HINT = "Use --show-all to see older results."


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
    word = _SEVERITY_WORDS[item.severity.value]
    lines = [
        f"{_INDENT}[{word}] {sanitize(item.title)}",
        f"{_INDENT * 2}Found: {sanitize(item.found)}",
        f"{_INDENT * 2}Means: {sanitize(item.means)}",
        f"{_INDENT * 2}What to do:",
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
        lines = [f"{name}: could not check. {sanitize(result.reason)}"]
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
        f"{words.sentence} {words.line}."
    ]
    for result in report.results:
        lines.append("")
        lines += _check_lines(result)
    if report.dropped:
        lines += ["", SHOW_ALL_HINT]
    return "\n".join(lines) + "\n"


def render_report(report: Report) -> str:
    """Render ``report``, hiding identifying details as it says.

    ``report`` must be the raw report the rules built; the text shown
    is built from it here, on every call. Anything else raises
    ``NotSafeError`` before anything is printed.
    """
    if type(report) is not Report:
        raise NotSafeError("only a raw report can be shown")
    return _render(report.shown())


def print_report(report: Report, write: Callable[[str], object]) -> int:
    """Write the report with ``write``; fail closed if hiding fails."""
    try:
        text = render_report(report)
    except Exception:  # noqa: BLE001 - show nothing rather than leak
        write(HIDING_FAILED + "\n")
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
