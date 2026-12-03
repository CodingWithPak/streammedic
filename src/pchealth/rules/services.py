"""Rules for the stopping-services check.

A service is a background program Windows runs for you. One that
fails again and again is worth fixing.

Each finding's own text names a service only by the spelling of the
fixed list in ``servicenames``; any other service is "a service". The
findings that name each service as Windows gives it are kept apart, in
``Finding.named``, and shown only with hiding off.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from pchealth.model import CheckResult, Finding, Severity
from pchealth.powershell import PsResult
from pchealth.servicenames import known_service
from pchealth.rules._common import (
    LOOK_BACK_DAYS,
    clean_text,
    counted,
    in_all,
    listed,
    most_recently,
    name_digest,
    parse_time,
    times,
    too_long_length,
    whole_number,
)

NAME = "Services"
OK_LINE = f"No services kept stopping in the last {LOOK_BACK_DAYS} days."

# The same service failing this many times is a warning, then bad.
WARN_AT = 3
BAD_AT = 8
# Two or more warning-level services are shown as one finding.
MERGE_AT = 2
# A merged finding names this many services, then says how many more.
MAX_LISTED = 8

# Which property of each event holds the service name (0 is the first).
# Most events start with the name; 7009 starts with the timeout in
# milliseconds ("A timeout was reached (%1 milliseconds) while waiting
# for the %2 service to connect"), so its name is the second property.
NAME_POSITION = {
    7000: 0,
    7009: 1,
    7023: 0,
    7024: 0,
    7031: 0,
    7034: 0,
}

# A service that times out logs 7009 for the timeout and then 7000 for
# the failed start. A 7009 and a 7000 for one service this close
# together are one failed start.
START_TIMEOUT_EVENT = 7009
START_FAILED_EVENT = 7000
START_PAIR_SECONDS = 60

# Extra first steps for services whose name hints at what they drive.
_HINTS = (
    (
        "audio",
        (
            "Update the sound driver from the PC maker's or the sound "
            "card maker's website.",
            "Check which audio add-on software is installed, such as "
            "equalizers, voice changers or virtual audio cables, and "
            "update or reinstall it.",
        ),
    ),
    (
        "bluetooth",
        (
            "Update the Bluetooth driver from the PC maker's website.",
            "Check which Bluetooth add-on software is installed, and "
            "update or reinstall it.",
        ),
    ),
)

_MEANS_ONE = (
    "Windows runs this service in the background, and it keeps "
    "failing. Anything that relies on it can misbehave or "
    "stop working."
)
_MEANS_MANY = (
    "Windows runs these services in the background, and they keep "
    "failing. Anything that relies on them can misbehave or "
    "stop working."
)
_MEANS_MERGED = (
    "Windows runs these services in the background, and each "
    "failed a few times. Anything that relies on them can "
    "misbehave now and then."
)


@dataclass
class _Tally:
    name: str
    known: str | None
    events: list[tuple[int, datetime]] = field(default_factory=list)

    @property
    def moments(self) -> list[datetime]:
        return failures(self.events)

    @property
    def count(self) -> int:
        return len(self.moments)

    @property
    def latest(self) -> datetime:
        return max(self.moments)


def failures(events: list[tuple[int, datetime]]) -> list[datetime]:
    """The moment of each failure of one service, from its events.

    A 7009 and a 7000 within ``START_PAIR_SECONDS`` of each other are
    one failed start, dated by the first. Each event pairs at most once;
    every other event is a failure of its own.
    """
    window = timedelta(seconds=START_PAIR_SECONDS)
    pair = {START_TIMEOUT_EVENT, START_FAILED_EVENT}
    moments: list[datetime] = []
    waiting: tuple[int, datetime] | None = None
    for event_id, moment in sorted(events, key=lambda event: event[1]):
        if (
            event_id in pair
            and waiting is not None
            and waiting[0] != event_id
            and moment - waiting[1] <= window
        ):
            waiting = None
            continue
        moments.append(moment)
        if event_id in pair:
            waiting = (event_id, moment)
    return moments


def _raw_name(record: dict) -> object:
    """The name property of the event, as Windows gives it."""
    event_id = whole_number(record.get("id"))
    props = record.get("props")
    if event_id not in NAME_POSITION or not isinstance(props, list):
        return None
    position = NAME_POSITION[event_id]
    if position >= len(props):
        return None
    return props[position]


def _property(record: dict, field: str) -> object:
    """What the collector returned in list ``field`` for the name."""
    event_id = whole_number(record.get("id"))
    values = record.get(field)
    if event_id not in NAME_POSITION or not isinstance(values, list):
        return None
    position = NAME_POSITION[event_id]
    return values[position] if position < len(values) else None


def service_name(record: dict) -> str | None:
    """The name of the service a record is about, as shown, or None.

    A name that is empty or only digits (a timeout, an error number) is
    not a service.
    """
    name = clean_text(_raw_name(record))
    if name is None or name.isdecimal():
        return None
    return name


def _known(record: dict) -> str | None:
    """The list's spelling of the service, only for a name not cut."""
    length = whole_number(_property(record, "lens"))
    if length is None or too_long_length(length):
        return None
    return known_service(_raw_name(record))


def _steps(names: list[str], many: bool) -> tuple[str, ...]:
    steps = [
        (
            "Restart the PC, which gives the services a clean start."
            if many
            else "Restart the PC, which gives the service a clean start."
        )
    ]
    lowered = " ".join(names).lower()
    for keyword, extra in _HINTS:
        if keyword in lowered:
            steps.extend(extra)
    steps.append("Install any waiting Windows updates, then restart again.")
    steps.append(
        "If any of these services belong to software you installed, "
        "reinstall that software from the maker's website."
        if many
        else "If the service belongs to software you installed, "
        "reinstall that software from the maker's website."
    )
    return tuple(steps)


def _severity(count: int) -> Severity:
    return Severity.BAD if count >= BAD_AT else Severity.WARN


def _finding(name: str, tally: _Tally) -> Finding:
    """One service by ``name``: the list's spelling, or Windows' own."""
    return Finding(
        severity=_severity(tally.count),
        title=f"{name} keeps stopping",
        found=(
            f"{name} failed {times(tally.count)} in the last "
            f"{LOOK_BACK_DAYS} days{most_recently(tally.latest)}."
        ),
        means=_MEANS_ONE,
        do=_steps([name], many=False),
        latest=tally.latest,
    )


def _unknown_finding(tallies: list[_Tally]) -> Finding:
    """Every unlisted service of one severity, without a name."""
    total = sum(t.count for t in tallies)
    latest = max(t.latest for t in tallies)
    many = len(tallies) > 1
    subject = f"{len(tallies)} services" if many else "A service"
    return Finding(
        severity=_severity(min(t.count for t in tallies)),
        title=f"{subject} {'keep' if many else 'keeps'} stopping",
        found=(
            f"{subject} failed {in_all(total) if many else times(total)} "
            f"in the last {LOOK_BACK_DAYS} days{most_recently(latest)}."
        ),
        means=_MEANS_MANY if many else _MEANS_ONE,
        do=_steps([], many=many),
        latest=latest,
    )


def _by_count(tallies: list[_Tally]) -> list[_Tally]:
    return sorted(
        tallies,
        key=lambda t: (-t.count, -t.latest.timestamp(), t.known or "", t.name),
    )


def _safe_list(ordered: list[_Tally]) -> tuple[str, list[str]]:
    """The list of a merged finding with listed names only."""
    shown = [t for t in ordered if t.known][:MAX_LISTED]
    rest = [t for t in ordered if t not in shown]
    entries = [counted(t.known, t.count) for t in shown]
    if len(rest) > 1:
        other = "other " if entries else ""
        total = in_all(sum(t.count for t in rest))
        entries.append(f"{len(rest)} {other}services, {total}")
    elif rest:
        one = "another service" if entries else "a service"
        entries.append(f"{one}, {times(rest[0].count)}")
    return listed(entries), [t.known for t in shown]


def _full_list(ordered: list[_Tally]) -> tuple[str, list[str]]:
    """The list of a merged finding with the names Windows gives."""
    text = listed([counted(t.name, t.count) for t in ordered[:MAX_LISTED]])
    if len(ordered) > MAX_LISTED:
        text += f"; and {len(ordered) - MAX_LISTED} more"
    return text, [t.name for t in ordered]


def _merged_finding(
    tallies: list[_Tally], others: bool, safe: bool
) -> Finding:
    """The services that failed a few times, as one finding."""
    ordered = _by_count(tallies)
    text, names = (_safe_list if safe else _full_list)(ordered)
    latest = max(t.latest for t in tallies)
    word = "other services" if others else "services"
    return Finding(
        severity=Severity.WARN,
        title=f"{len(tallies)} {word} stopped a few times",
        found=(
            f"In the last {LOOK_BACK_DAYS} days these services failed: "
            f"{text}{most_recently(latest)}."
        ),
        means=_MEANS_MERGED,
        do=_steps(names, many=True),
        latest=latest,
    )


def _one_each(tallies: list[_Tally]) -> list[Finding]:
    """A finding per listed service, and one for all the others."""
    findings = [
        dataclasses.replace(_finding(t.known, t), named=(_finding(t.name, t),))
        for t in tallies
        if t.known
    ]
    unknown = [t for t in tallies if not t.known]
    if unknown:
        findings.append(
            dataclasses.replace(
                _unknown_finding(unknown),
                named=tuple(_finding(t.name, t) for t in unknown),
            )
        )
    return findings


def evaluate(collected: PsResult) -> CheckResult:
    """Turn the services collector's result into findings.

    Each finding's own text uses listed names only; ``named`` holds the
    findings with the names Windows gives, shown only with hiding off.
    """
    if not collected.ok:
        return CheckResult.could_not_check(NAME, collected.reason)

    tallies: dict[str, _Tally] = {}
    for record in collected.records:
        if not isinstance(record, dict):
            continue
        name = service_name(record)
        identity = name_digest(_property(record, "ids"))
        moment = parse_time(record.get("time"))
        event_id = whole_number(record.get("id"))
        if name is None or identity is None or moment is None:
            continue
        # The only tally key: the digest the collector made of the
        # whole, exact name.
        tallies.setdefault(
            identity, _Tally(name, _known(record))
        ).events.append((event_id, moment))

    bad = [t for t in tallies.values() if t.count >= BAD_AT]
    warn = [t for t in tallies.values() if WARN_AT <= t.count < BAD_AT]
    findings = _one_each(bad)
    if len(warn) >= MERGE_AT:
        others = bool(bad)
        findings.append(
            dataclasses.replace(
                _merged_finding(warn, others, safe=True),
                named=(_merged_finding(warn, others, safe=False),),
            )
        )
    else:
        findings += _one_each(warn)
    return CheckResult.from_findings(NAME, findings, OK_LINE)
