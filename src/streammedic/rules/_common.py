"""Small helpers shared by the rule modules. Pure: no clock, no files."""

from __future__ import annotations

import re
from datetime import datetime, timezone

# Said once, in streammedic.lookback; the collectors ask with it too.
from streammedic.lookback import LOOK_BACK_DAYS  # noqa: F401 - shared here
from streammedic.textlimit import MAX_TEXT_CHARS

_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
# Windows writes seven fractional digits; older parsers accept six.
_LONG_FRACTION = re.compile(r"(\.\d{6})\d+")
_ASCII_LETTER = re.compile(r"[A-Za-z]")


def whole_number(value: object) -> int | None:
    """Return ``value`` if it is a real integer (not a bool), else None."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def clean_text(value: object) -> str | None:
    """Return ``value`` tidied and cut for display, or None.

    Display only: names are tallied by ``name_digest``, never by this.
    """
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text[:MAX_TEXT_CHARS] if text else None


def too_long_length(length: int) -> bool:
    """True when a name of ``length`` characters is longer than the cap.

    Such a name is never a listed one: the list is matched on whole
    names, and a cut name could read as one.
    """
    return length > MAX_TEXT_CHARS


_DIGEST = re.compile(r"[0-9a-f]{64}")


def name_digest(value: object) -> str | None:
    """The collector's SHA-256 digest of a whole name, or None.

    It is the one identity of a name: every tally is keyed by it. It is
    never shown.
    """
    if isinstance(value, str) and _DIGEST.fullmatch(value):
        return value
    return None


def parse_time(value: object) -> datetime | None:
    """Read an ISO time string; a time with no zone counts as UTC."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(
            _LONG_FRACTION.sub(r"\1", value.strip())
        )
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def format_date(moment: datetime) -> str:
    """Write a date the way a person reads it: ``Nov 12, 2026``."""
    return f"{_MONTHS[moment.month - 1]} {moment.day}, {moment.year}"


def times(count: int) -> str:
    """Say a count of events: ``once``, ``2 times``."""
    return "once" if count == 1 else f"{count} times"


def counted(name: str, count: int) -> str:
    """One entry of a list: ``UPnP Device Host, 4 times``."""
    return f"{name}, {times(count)}"


def listed(entries: list[str]) -> str:
    """Entries made by ``counted``, joined by semicolons."""
    return "; ".join(entries)


def most_recently(moment: datetime | None) -> str:
    """The tail of a sentence naming the latest date, or nothing."""
    if moment is None:
        return ""
    return f", most recently on {format_date(moment)}"


def latest_of(moments: list[datetime]) -> datetime | None:
    """The newest of ``moments``, or None when there are none."""
    return max(moments) if moments else None


def drive_letter(value: object) -> str | None:
    """A drive letter to show: exactly one ASCII letter, in upper case.

    The original text is checked before its case is changed, so no
    other character can become a letter. Anything else gives None.
    """
    if isinstance(value, str) and _ASCII_LETTER.fullmatch(value):
        return value.upper()
    return None


def in_all(count: int) -> str:
    """Say a total over several things: ``once``, ``7 times in all``."""
    return "once" if count == 1 else f"{count} times in all"
