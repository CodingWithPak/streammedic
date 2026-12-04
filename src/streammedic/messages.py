"""The words both views place around the findings.

The verdict's words live in ``verdict``; these are the rest: the word
for each severity, the "could not check" phrase, the heading over the
steps, the hints that name text mode's options and the command line's
usage text. A view places them
and writes none of its own, so the window and text mode read the same.
"""

from __future__ import annotations

from streammedic.model import Severity

SEVERITY_WORDS = {
    Severity.BAD: "Problem",
    Severity.WARN: "Warning",
    Severity.OK: "OK",
}
COULD_NOT_CHECK = "Could not check."
STEPS_HEADING = "What to do"

# Text mode's own options are named here so that view writes no
# sentence; the window has switches instead.
SHOW_ALL_HINT = "Use --show-all to see older results."
HIDE_FAILED_HINT = "Run again, or use --show-identifying on a private screen."

# The command line's own words (``python -m streammedic``).
USAGE = (
    "usage: python -m streammedic [--text [--show-identifying] [--show-all]]"
    " [--help]\n"
    "  (no option)         open the window\n"
    "  --text              scan this PC and print the result as plain text\n"
    "  --show-identifying  with --text, show names, paths and addresses\n"
    "  --show-all          with --text, also show older results\n"
    "  --help              show this message"
)
SCAN_CANCELLED = "Scan cancelled."


def severity_word(severity: Severity) -> str:
    """The one word a view shows for ``severity``."""
    return SEVERITY_WORDS[severity]


def could_not_check(reason: str) -> str:
    """The line for a check that could not run, ending with ``reason``.

    ``reason`` is placed as given; a view makes it safe to show first.
    """
    return f"{COULD_NOT_CHECK} {reason}".strip()
