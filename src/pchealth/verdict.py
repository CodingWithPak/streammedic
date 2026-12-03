"""The words of the verdict: one sentence, one quiet line, one lamp.

Pure: a report goes in, the words and the lamp to light come out. The
state is carried by the sentence, never by colour alone. Both the
window and the text mode take their verdict from here, so they always
agree; with no check run there is no lamp.
"""

from __future__ import annotations

from dataclasses import dataclass

from pchealth.lookback import RECENT_DAYS
from pchealth.model import Light, Report, ShownReport, ShownResult

SCANNING = "Looking at this PC…"
SCANNING_LINE = "Reading the event logs, devices, disk and memory."
HEALTHY = "This PC looks healthy."
NOTHING_CHECKED = "Nothing could be checked."
CLEAN_SO_FAR = "Nothing wrong in the checks that ran."
FAILED = "The scan could not finish."
FAILED_LINE = "Nothing was changed on this PC. You can scan again."
HIDE_FAILED = "Personal details could not be hidden, so nothing is shown."
HIDE_FAILED_LINE = "You can scan again."
NOTHING_NEW = f"Nothing new in the last {RECENT_DAYS} days."
NOTHING_NEW_SO_FAR = (
    f"Nothing new in the last {RECENT_DAYS} days in the checks that ran."
)

LIGHT_WORDS = {
    Light.GREEN: "Green",
    Light.YELLOW: "Yellow",
    Light.RED: "Red",
}
NO_LIGHT = "no light"

_NUMBER_WORDS = (
    "No",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
)


@dataclass(frozen=True)
class Verdict:
    """What the top of the screen says."""

    sentence: str
    line: str
    lamp: Light | None


def count_words(count: int) -> str:
    """A small number as a word, a larger one as digits."""
    return _NUMBER_WORDS[count] if count < len(_NUMBER_WORDS) else str(count)


def light_word(lamp: Light | None) -> str:
    """The lamp in one word, or "no light" when none is lit."""
    return LIGHT_WORDS.get(lamp, NO_LIGHT) if lamp is not None else NO_LIGHT


def _checks_line(report: Report) -> str:
    return f"{report.checks_ran} of {report.checks_total} checks ran"


def hidden_phrase(dropped: int, problems: int) -> str:
    """Say how many older results are hidden and how serious they are.

    ``problems`` of the ``dropped`` are of the worst severity; the rest
    are warnings. ``One older problem is hidden.``
    """
    count = count_words(dropped)
    are = "is" if dropped == 1 else "are"
    if problems == 0:
        kind = "warning" if dropped == 1 else "warnings"
        return f"{count} older {kind} {are} hidden."
    if problems == dropped:
        kind = "problem" if dropped == 1 else "problems"
        return f"{count} older {kind} {are} hidden."
    some = (
        "a problem"
        if problems == 1
        else f"{count_words(problems).lower()} problems"
    )
    return f"{count} older results are hidden, including {some}."


@dataclass(frozen=True)
class CheckWords:
    """What one check says about the results it left out.

    ``instead`` takes the place of the findings when every one was left
    out; ``after`` follows the findings when only some were. Both are
    empty when nothing was left out.
    """

    instead: str = ""
    after: str = ""


def of_check(result: ShownResult) -> CheckWords:
    """The words for one shown check about its older results."""
    if not result.dropped:
        return CheckWords()
    phrase = hidden_phrase(result.dropped, result.dropped_problems)
    if result.findings:
        return CheckWords(after=phrase)
    return CheckWords(instead=f"{NOTHING_NEW} {phrase}")


def _recent_sentence(report: ShownReport, line: str) -> Verdict:
    """The verdict when older findings were left out of ``report``."""
    phrase = hidden_phrase(report.dropped, report.dropped_problems)
    count = len(report.findings)
    if count:
        noun = "thing needs" if count == 1 else "things need"
        first = f"{count_words(count)} recent {noun} attention."
    elif report.checks_ran == report.checks_total:
        first = NOTHING_NEW
    else:
        first = NOTHING_NEW_SO_FAR
    return Verdict(f"{first} {phrase}", line, report.light)


def of_report(report: Report | ShownReport) -> Verdict:
    """The verdict for a finished report.

    The lamp comes from each check's status, so older results that are
    left out never change it; the sentence then says what is hidden.
    """
    line = _checks_line(report)
    if report.checks_ran == 0:
        return Verdict(NOTHING_CHECKED, line, None)
    # Only a shown report can have left anything out.
    if isinstance(report, ShownReport) and report.dropped:
        return _recent_sentence(report, line)
    if report.light is Light.GREEN:
        if report.checks_ran == report.checks_total:
            return Verdict(HEALTHY, line, Light.GREEN)
        return Verdict(CLEAN_SO_FAR, line, Light.GREEN)
    count = len(report.findings)
    noun = "thing needs" if count == 1 else "things need"
    return Verdict(
        f"{count_words(count)} {noun} attention.", line, report.light
    )
