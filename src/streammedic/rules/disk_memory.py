"""Rules for the disk and memory check.

Each finding's own text shows a disk by its kind and a maker from the
fixed list in ``devicemaker``, never its name, model, serial or label;
a drive by a letter checked to be one ASCII letter; and free space as
a rounded figure. The findings with the disk's name as Windows gives
it are kept apart, in ``Finding.named``, and shown only with hiding
off.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime

from streammedic import devicetext
from streammedic.devicekind import Kind
from streammedic.devicemaker import maker_of
from streammedic.figures import Figure, gigabytes, percent_of
from streammedic.model import CheckResult, Finding, Note, Severity, ToolNote
from streammedic.numberwords import count_words
from streammedic.powershell import PsResult
from streammedic.rules._common import (
    LOOK_BACK_DAYS,
    clean_text,
    drive_letter,
    latest_of,
    most_recently,
    parse_time,
    times,
    whole_number,
)

NAME = "Disk and memory"
OK_LINE = "Disks are healthy, drives have room and memory is fine."

# A drive with less free space than this (percent) is a warning, then bad.
FREE_WARN_PERCENT = 10
FREE_BAD_PERCENT = 5
FREE_EDGES = (FREE_BAD_PERCENT, FREE_WARN_PERCENT)
# Said before a free-space figure that is shown as an edge while the
# exact value is under it, so one figure never reads at two levels.
JUST_UNDER = "just under"
# Memory in use above this (percent) at scan time is a warning.
MEMORY_WARN_PERCENT = 90
# This many low-memory events in the window is a warning.
LOW_MEMORY_WARN_AT = 1

HEALTHY = "healthy"
# Windows says "Unknown" when it cannot tell. That is not a failing
# disk, and not a healthy one either: the report says it could not be
# read.
UNKNOWN_HEALTH = "unknown"

# Said for what was read and found fine; what was not read is a note.
_DISKS_FINE = "disks are healthy"
_ROOM_FINE = "drives have room"
_MEMORY_FINE = "memory is fine"
NOTHING_WRONG = "Nothing wrong was found."
NO_DISKS_NOTE = ToolNote(Note.NO_DISKS)
NO_VOLUMES_NOTE = ToolNote(Note.NO_VOLUMES)
NO_MEMORY_NOTE = ToolNote(Note.NO_MEMORY)
DISK = Kind("disk", "disks")
# Health words Windows gives, and the words shown for them when hidden.
_HEALTH_WORDS = {"warning": "warning", "unhealthy": "unhealthy"}
NOT_HEALTHY = "not healthy"
_DISK_MEANS = (
    "The drive is failing or close to it. Files on it can be "
    "lost without warning."
)
_DISK_STEPS = (
    "Back up your important files to another drive or to cloud "
    "storage now, before anything else.",
    "Keep using the PC as little as you can until the backup is done.",
    "Take the PC to a repair shop to test the drive, and plan "
    "to replace it.",
)


def _disk_finding(name: str | None, health: str) -> Finding:
    """One disk by the name Windows gives it (hiding off)."""
    if name is None:
        title = "A disk is not healthy"
        found = f"Windows reports a disk as {health.lower()}."
    else:
        title = f"A disk is not healthy: {name}"
        found = (
            f"Windows reports the health of this disk as {health.lower()}; "
            f"the disk is called {name}."
        )
    return Finding(
        severity=Severity.BAD,
        title=title,
        found=found,
        means=_DISK_MEANS,
        do=_DISK_STEPS,
    )


def _safe_disk_finding(maker: str | None, word: str, count: int) -> Finding:
    """Disks by maker and kind only, with the tool's health word."""
    disks = devicetext.phrase(DISK, maker, count)
    verb = "is" if count == 1 else "are"
    return Finding(
        severity=Severity.BAD,
        title=f"{disks[0].upper()}{disks[1:]} {verb} not healthy",
        found=f"Windows reports the health of {disks} as {word}.",
        means=_DISK_MEANS,
        do=_DISK_STEPS,
    )


def _disk_findings(unhealthy: list[tuple[str | None, str]]) -> list[Finding]:
    """The unhealthy disks, grouped by maker and health word."""
    groups: dict[tuple, list[Finding]] = {}
    for name, health in unhealthy:
        word = _HEALTH_WORDS.get(health.lower(), NOT_HEALTHY)
        key = (maker_of(name) or "", word)
        groups.setdefault(key, []).append(_disk_finding(name, health))
    return [
        dataclasses.replace(
            _safe_disk_finding(maker or None, word, len(named)),
            named=tuple(named),
        )
        for (maker, word), named in sorted(groups.items())
    ]


def _volume_steps(bad: bool) -> tuple[str, ...]:
    steps = [
        "Move photos, videos and large downloads you want to keep to "
        "another drive or to cloud storage.",
        "Open Settings, System, Storage to see what takes the most space.",
    ]
    if bad:
        steps.append(
            "Do this soon: Windows needs room on this drive to run and "
            "to install updates."
        )
    return tuple(steps)


_VOLUME_MEANS = (
    "A nearly full drive slows the PC down and stops Windows "
    "from installing updates."
)


def _free_percent(percent: Figure, tenths: bool) -> str:
    """A drive's free percent as shown: to a tenth, or to a whole.

    Comes with "just under" when the exact value is under one of the
    free-space edges but the shown figure equals it.
    """
    shown = percent.one_decimal() if tenths else str(percent.whole())
    hides_edge = (
        percent.one_decimal_just_under if tenths else percent.whole_just_under
    )
    if any(hides_edge(edge) for edge in FREE_EDGES):
        return f"{JUST_UNDER} {shown}%"
    return f"{shown}%"


def _volume_finding(letter: str, size: int, free: int) -> Finding:
    """A drive with its exact figures (hiding off)."""
    bad = free * 100 < size * FREE_BAD_PERCENT
    return Finding(
        severity=Severity.BAD if bad else Severity.WARN,
        title=(
            f"Drive {letter}: is almost full"
            if bad
            else (f"Drive {letter}: is running low on space")
        ),
        found=(
            f"Drive {letter}: has "
            f"{_free_percent(percent_of(free, size), tenths=True)} "
            f"free ({gigabytes(free).trimmed()} GB of "
            f"{gigabytes(size).trimmed()} GB)."
        ),
        means=_VOLUME_MEANS,
        do=_volume_steps(bad),
    )


def _safe_volume_finding(letter: str | None, size: int, free: int) -> Finding:
    """A drive with rounded figures, by a checked letter or none."""
    bad = free * 100 < size * FREE_BAD_PERCENT
    drive = f"Drive {letter}:" if letter else "A drive"
    return Finding(
        severity=Severity.BAD if bad else Severity.WARN,
        title=(
            f"{drive} is almost full"
            if bad
            else f"{drive} is running low on space"
        ),
        found=(
            f"{drive} has "
            f"{_free_percent(percent_of(free, size), tenths=False)} free "
            f"(about {gigabytes(free).whole()} GB)."
        ),
        means=_VOLUME_MEANS,
        do=_volume_steps(bad),
    )


def _memory_finding(total_kb: int, free_kb: int) -> Finding:
    used = percent_of(total_kb - free_kb, total_kb).whole()
    return Finding(
        severity=Severity.WARN,
        title="Memory is nearly full",
        found=f"{used}% of the PC's memory was in use during the scan.",
        means=(
            "When memory runs out, the PC slows down and programs can "
            "freeze or close."
        ),
        do=(
            "Save your work and close programs you are not using.",
            "Open Task Manager (Ctrl+Shift+Esc) and sort by Memory to "
            "see which program uses the most.",
            "Restart the PC to clear memory.",
            "If memory is this full during normal use, adding more "
            "memory to the PC will help.",
        ),
    )


def _low_memory_finding(moments: list[datetime]) -> Finding:
    latest = latest_of(moments)
    return Finding(
        severity=Severity.WARN,
        title="Windows ran out of memory",
        found=(
            f"Windows warned of low memory {times(len(moments))} in the "
            f"last {LOOK_BACK_DAYS} days{most_recently(latest)}."
        ),
        means=(
            "Programs used up nearly all the memory, which slows the PC "
            "and can close programs without notice."
        ),
        do=(
            "Close programs you are not using, especially browsers with "
            "many tabs.",
            "Open Task Manager (Ctrl+Shift+Esc) and sort by Memory to "
            "see which program uses the most.",
            "If it keeps happening, adding more memory to the PC will "
            "help.",
        ),
        latest=latest,
    )


def _disks(count: int) -> str:
    return "one disk" if count == 1 else f"{count_words(count).lower()} disks"


def _ok_line(disks_fine: bool, room_read: bool, memory_read: bool) -> str:
    """The all-good line, claiming only what was read and found fine."""
    parts = [
        part
        for part, said in (
            (_DISKS_FINE, disks_fine),
            (_ROOM_FINE, room_read),
            (_MEMORY_FINE, memory_read),
        )
        if said
    ]
    if not parts:
        return NOTHING_WRONG
    text = (
        parts[0]
        if len(parts) == 1
        else (", ".join(parts[:-1]) + " and " + parts[-1])
    )
    return text[0].upper() + text[1:] + "."


def _readable_space(size: int | None, free: int | None) -> bool:
    """Whether a drive's size and free space are figures to judge.

    A locked BitLocker drive, for example, reports a size of zero.
    """
    return (
        size is not None
        and free is not None
        and 0 <= free <= size
        and size > 0
    )


def evaluate(collected: PsResult) -> CheckResult:
    """Turn the disk and memory collector's result into findings."""
    if not collected.ok:
        return CheckResult.could_not_check(NAME, collected.reason)

    findings: list[Finding] = []
    unhealthy: list[tuple[str | None, str]] = []
    memory_done = False
    low_memory: list[datetime] = []
    disks_seen = 0
    disks_unread = 0
    volumes_seen = 0
    # Fixed drives whose free space could not be read, by checked
    # letter or None. They stay in the check: each gets a note, and the
    # all-good line does not say drives have room.
    volumes_unread: list[str | None] = []

    for record in collected.records:
        if not isinstance(record, dict):
            continue
        kind = record.get("kind")
        if kind == "disk":
            disks_seen += 1
            name = clean_text(record.get("name"))
            health = clean_text(record.get("health"))
            if health is None or health.lower() == UNKNOWN_HEALTH:
                disks_unread += 1
                continue
            if health.lower() == HEALTHY:
                continue
            unhealthy.append((name, health))
        elif kind == "volume":
            # A volume with no valid letter is still checked; it is
            # called "a drive".
            letter = drive_letter(record.get("letter"))
            size = whole_number(record.get("size"))
            free = whole_number(record.get("free"))
            if not _readable_space(size, free):
                volumes_unread.append(letter)
                continue
            volumes_seen += 1
            if free * 100 < size * FREE_WARN_PERCENT:
                safe = _safe_volume_finding(letter, size, free)
                if letter is not None:
                    safe = dataclasses.replace(
                        safe, named=(_volume_finding(letter, size, free),)
                    )
                findings.append(safe)
        elif kind == "memory" and not memory_done:
            total = whole_number(record.get("total_kb"))
            free = whole_number(record.get("free_kb"))
            if total is None or free is None or total <= 0:
                continue
            if free < 0 or free > total:
                continue
            memory_done = True
            if (total - free) * 100 > total * MEMORY_WARN_PERCENT:
                findings.append(_memory_finding(total, free))
        elif kind == "lowmemory":
            moment = parse_time(record.get("time"))
            if moment is not None:
                low_memory.append(moment)

    findings += _disk_findings(unhealthy)
    if len(low_memory) >= LOW_MEMORY_WARN_AT:
        findings.append(_low_memory_finding(low_memory))

    notes = []
    if not disks_seen:
        notes.append(NO_DISKS_NOTE)
    elif disks_unread:
        notes.append(ToolNote(Note.HEALTH_UNREAD, disks_unread))
    if not volumes_seen and not volumes_unread:
        notes.append(NO_VOLUMES_NOTE)
    # In letter order, then those with no letter, whatever the order the
    # records came in.
    volumes_unread.sort(key=lambda d: (d is None, d or ""))
    notes += [ToolNote(Note.SPACE_UNREAD, drive=d) for d in volumes_unread]
    if not memory_done:
        notes.append(NO_MEMORY_NOTE)
    ok_line = _ok_line(
        disks_seen > 0 and not disks_unread,
        volumes_seen > 0 and not volumes_unread,
        memory_done,
    )
    return CheckResult.from_findings(NAME, findings, ok_line, notes)
