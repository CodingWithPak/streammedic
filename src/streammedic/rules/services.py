"""Rules for the stopping-services check.

A service is a background program Windows runs for you. One that
stops again and again is worth a look. Windows records three kinds of
stop: it crashed (terminated unexpectedly), it did not start, or it
reported an error and stopped. A finding's level comes from the count
of all its incidents, whatever their kinds; its words say which kinds
Windows recorded. A record in the exemption table
(``serviceexemptions``) is not an incident.

Each finding's own text names a service only by the spelling of the
fixed list in ``servicenames``; any other service is "a service". The
findings that name each service as Windows gives it are kept apart, in
``Finding.named``, and shown only with hiding off.
"""

from __future__ import annotations

import dataclasses
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from streammedic.collectors.services import (
    ERROR_POSITION,
    ERROR_STOP_EVENT,
    NAME_POSITION,
    SERVICE_ERROR_STOP_EVENT,
    START_FAILED_EVENT,
    START_TIMEOUT_EVENT,
    UNEXPECTED_STOP_EVENTS,
)
from streammedic.model import CheckResult, Finding, Severity
from streammedic.powershell import PsResult
from streammedic.serviceexemptions import is_exempt
from streammedic.servicenames import WINDOWS_SERVICES, known_service
from streammedic.rules._common import (
    LOOK_BACK_DAYS,
    clean_text,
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

# A 7009 and a 7000 for one service this close together are one failed
# start (the event numbers are defined with the collector's command).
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
# The merged finding's words hold for every kind: a service that did not
# start did not stop, and one that reported an error did not fail.
_MERGED_TITLE_VERB = "had trouble a few times"
_MEANS_MERGED = (
    "Windows runs these services in the background, and each "
    "had trouble a few times. Anything that relies on them can "
    "misbehave now and then."
)
# Said when every incident is a reported error: Windows recorded the
# reason the service gave, not that anything is broken.
_MEANS_ERROR_ONE = (
    "The service reported an error and stopped. This matters if "
    "something that uses it is misbehaving."
)
_MEANS_ERROR_MANY = (
    "The services reported an error and stopped. This matters if "
    "something that uses them is misbehaving."
)


class Kind(Enum):
    """What Windows recorded about one stop of a service."""

    CRASHED = "terminated unexpectedly"
    DID_NOT_START = "failed to start or timed out"
    REPORTED_ERROR = "terminated with an error it reported"


# The one table from event number to kind.
_KIND_OF_EVENT = {
    **{event: Kind.CRASHED for event in UNEXPECTED_STOP_EVENTS},
    START_FAILED_EVENT: Kind.DID_NOT_START,
    START_TIMEOUT_EVENT: Kind.DID_NOT_START,
    ERROR_STOP_EVENT: Kind.REPORTED_ERROR,
    SERVICE_ERROR_STOP_EVENT: Kind.REPORTED_ERROR,
}
# The order in which kinds are named in a sentence.
_KIND_ORDER = (Kind.CRASHED, Kind.DID_NOT_START, Kind.REPORTED_ERROR)
# The words for each kind: after "keeps" in a title, and in a found line.
_TITLE_VERB = {
    Kind.CRASHED: "crashing",
    Kind.DID_NOT_START: "failing to start",
    Kind.REPORTED_ERROR: "reporting an error and stopping",
}
_FOUND_VERB = {
    Kind.CRASHED: "crashed",
    Kind.DID_NOT_START: "failed to start",
    Kind.REPORTED_ERROR: "reported an error and stopped",
}
# The title's verb when the incidents are of more than one kind.
_MIXED_TITLE_VERB = "stopping"

# A whole error insertion string as Windows writes it: ``%%50``.
_ERROR_INSERT = re.compile(r"%%(0|[1-9][0-9]{0,9})")
# A Win32 error in its HRESULT form, 0x8007xxxx (HRESULT_FROM_WIN32).
_WIN32_HRESULT = 0x80070000
_LARGEST_CODE = 0xFFFFFFFF

_WINDOWS_SERVICES = frozenset(WINDOWS_SERVICES)


def record_kind(event_id: object) -> Kind | None:
    """The kind of stop a record with ``event_id`` is, or None."""
    number = whole_number(event_id)
    return None if number is None else _KIND_OF_EVENT.get(number)


def error_code(record: dict) -> int | None:
    """The error code in a record's second property, or None.

    Only a whole, uncut ``%%<decimal>`` value is read; the HRESULT form
    of a Win32 error (0x8007xxxx) is read as that Win32 code. Anything
    else, missing, malformed or cut, is None and so never exempt.
    """
    props = record.get("props")
    lens = record.get("lens")
    if not isinstance(props, list) or not isinstance(lens, list):
        return None
    if ERROR_POSITION >= min(len(props), len(lens)):
        return None
    value = props[ERROR_POSITION]
    if not isinstance(value, str):
        return None
    if whole_number(lens[ERROR_POSITION]) != len(value):
        return None
    found = _ERROR_INSERT.fullmatch(value)
    if found is None:
        return None
    code = int(found.group(1))
    if code > _LARGEST_CODE:
        return None
    if code & 0xFFFF0000 == _WIN32_HRESULT:
        return code & 0xFFFF
    return code


@dataclass
class _Tally:
    name: str
    known: str | None
    events: list[tuple[int, datetime]] = field(default_factory=list)

    @property
    def incidents(self) -> list[tuple[int, datetime]]:
        return incidents(self.events)

    @property
    def count(self) -> int:
        return len(self.incidents)

    @property
    def latest(self) -> datetime:
        return max(moment for _event, moment in self.incidents)

    @property
    def kinds(self) -> Counter:
        return Counter(record_kind(event) for event, _ in self.incidents)

    @property
    def windows(self) -> bool:
        """True for a service on the fixed list of Windows services."""
        return self.known in _WINDOWS_SERVICES


def incidents(
    events: list[tuple[int, datetime]],
) -> list[tuple[int, datetime]]:
    """Each incident of one service, from its events: (event, moment).

    A 7009 and a 7000 within ``START_PAIR_SECONDS`` of each other are
    one failed start, dated by the first. Each event pairs at most once;
    every other event is an incident of its own.
    """
    window = timedelta(seconds=START_PAIR_SECONDS)
    pair = {START_TIMEOUT_EVENT, START_FAILED_EVENT}
    found: list[tuple[int, datetime]] = []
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
        found.append((event_id, moment))
        if event_id in pair:
            waiting = (event_id, moment)
    return found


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


def _steps(
    names: list[str], many: bool, windows: bool = False
) -> tuple[str, ...]:
    """The steps; ``windows`` true leaves out reinstalling software."""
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
    if not windows:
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


def _present(kinds: Counter) -> list[Kind]:
    return [kind for kind in _KIND_ORDER if kinds[kind]]


def _title(subject: str, kinds: Counter, many: bool) -> str:
    """ "<subject> keeps crashing", or "keeps stopping" for mixed kinds."""
    present = _present(kinds)
    verb = _TITLE_VERB[present[0]] if len(present) == 1 else _MIXED_TITLE_VERB
    return f"{subject} {'keep' if many else 'keeps'} {verb}"


def _what_happened(kinds: Counter, many: bool) -> str:
    """ "crashed 3 times", or the count of each kind when mixed."""
    present = _present(kinds)
    if len(present) == 1:
        (kind,) = present
        count = kinds[kind]
        return f"{_FOUND_VERB[kind]} {in_all(count) if many else times(count)}"
    parts = [f"{_FOUND_VERB[kind]} {times(kinds[kind])}" for kind in present]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _found(what: str, latest: datetime) -> str:
    """The found line: what happened, then the period and latest date."""
    return f"{what} in the last {LOOK_BACK_DAYS} days{most_recently(latest)}."


def _means(kinds: Counter, many: bool) -> str:
    if _present(kinds) == [Kind.REPORTED_ERROR]:
        return _MEANS_ERROR_MANY if many else _MEANS_ERROR_ONE
    return _MEANS_MANY if many else _MEANS_ONE


def _finding(name: str, tally: _Tally) -> Finding:
    """One service by ``name``: the list's spelling, or Windows' own."""
    kinds = tally.kinds
    return Finding(
        severity=_severity(tally.count),
        title=_title(name, kinds, many=False),
        found=_found(f"{name} {_what_happened(kinds, False)}", tally.latest),
        means=_means(kinds, many=False),
        do=_steps([name], many=False, windows=tally.windows),
        latest=tally.latest,
    )


def _unknown_finding(tallies: list[_Tally]) -> Finding:
    """Every unlisted service of one severity, without a name."""
    kinds = sum((t.kinds for t in tallies), Counter())
    latest = max(t.latest for t in tallies)
    many = len(tallies) > 1
    subject = f"{len(tallies)} services" if many else "A service"
    return Finding(
        severity=_severity(min(t.count for t in tallies)),
        title=_title(subject, kinds, many),
        found=_found(f"{subject} {_what_happened(kinds, many)}", latest),
        means=_means(kinds, many),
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
    entries = [_entry(t.known, t.kinds, many=False) for t in shown]
    if len(rest) > 1:
        other = "other " if entries else ""
        kinds = sum((t.kinds for t in rest), Counter())
        entries.append(_entry(f"{len(rest)} {other}services", kinds, True))
    elif rest:
        one = "another service" if entries else "a service"
        entries.append(_entry(one, rest[0].kinds, many=False))
    return listed(entries), [t.known for t in shown]


def _full_list(ordered: list[_Tally]) -> tuple[str, list[str]]:
    """The list of a merged finding with the names Windows gives."""
    text = listed(
        [_entry(t.name, t.kinds, many=False) for t in ordered[:MAX_LISTED]]
    )
    if len(ordered) > MAX_LISTED:
        text += f"; and {len(ordered) - MAX_LISTED} more"
    return text, [t.name for t in ordered]


def _entry(subject: str, kinds: Counter, many: bool) -> str:
    """One entry of a merged list: who, and what Windows recorded."""
    return f"{subject} {_what_happened(kinds, many)}"


def _merged_finding(
    tallies: list[_Tally], others: bool, safe: bool
) -> Finding:
    """The services that each had trouble a few times, as one finding."""
    ordered = _by_count(tallies)
    text, names = (_safe_list if safe else _full_list)(ordered)
    latest = max(t.latest for t in tallies)
    word = "other services" if others else "services"
    kinds = sum((t.kinds for t in tallies), Counter())
    error_only = _present(kinds) == [Kind.REPORTED_ERROR]
    return Finding(
        severity=Severity.WARN,
        title=f"{len(tallies)} {word} {_MERGED_TITLE_VERB}",
        found=(
            f"In the last {LOOK_BACK_DAYS} days, {text}"
            f"{most_recently(latest)}."
        ),
        means=_MEANS_ERROR_MANY if error_only else _MEANS_MERGED,
        do=_steps(names, many=True, windows=all(t.windows for t in tallies)),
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
        # A record in the exemption table is not an incident.
        if is_exempt(_known(record), event_id, error_code(record)):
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
