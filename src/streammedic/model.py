"""The shapes: Finding, CheckResult and Report.

Nothing here reads or writes anything; these are plain values that the
rules build and the display code reads.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, StrEnum

from streammedic.numberwords import count_words


class Severity(Enum):
    """How serious one finding is."""

    OK = 0
    WARN = 1
    BAD = 2


class Status(Enum):
    """The outcome of one check."""

    OK = "ok"
    WARN = "warn"
    BAD = "bad"
    COULD_NOT_CHECK = "could not check"


class Light(Enum):
    """The overall traffic light for a report."""

    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


@dataclass(frozen=True)
class Finding:
    """One thing worth a person's attention.

    ``latest`` is when the most recent matching event happened, if the
    finding comes from events; it only orders findings.

    ``named`` holds, for a finding whose own text is built only from the
    tool's tables (a device shown by maker and kind), the findings that
    name what it stands for (each device by its own name). The finding's
    own fields never hold that text. A view shows ``named`` only with
    hiding off; see ``Report.shown``.

    ``key`` says which finding a shown one is: its place among the raw
    findings of its check, followed by its place among that finding's
    ``named`` ones only when there are two or more. So a finding that is
    one row in both views keeps its key when hiding is switched. It is
    set only when a view is built, and is never shown, printed or
    compared.
    """

    severity: Severity
    title: str
    found: str
    means: str
    do: tuple[str, ...]
    latest: datetime | None = None
    named: tuple[Finding, ...] = ()
    key: tuple[int, ...] = field(default=(), compare=False, repr=False)


def sort_findings(findings: Iterable[Finding]) -> tuple[Finding, ...]:
    """Order findings worst first, then most recent first, then by text.

    The order depends on the findings only, never on the order of the
    records they came from.
    """
    return tuple(
        sorted(
            findings,
            key=lambda item: (
                -item.severity.value,
                -item.latest.timestamp() if item.latest else float("inf"),
                item.title,
                item.found,
            ),
        )
    )


# Said, with hiding on, for every check that could not run: the reason
# can hold text from Windows (an error naming a share, for example).
HIDDEN_REASON = "The reason is not shown while personal details are hidden."


class Note(StrEnum):
    """The tool's own notes about a check, chosen by name.

    A note is never free text: each is one of these sentences.
    ``HEALTH_UNREAD`` takes only a count, which the tool writes out;
    ``SPACE_UNREAD`` takes only a drive letter checked to be one letter
    from A to Z, or none ("a drive").
    """

    INCOMPLETE = (
        "This check reached its entry limit and may have missed some "
        "entries."
    )
    NO_DISKS = "Windows did not report the health of any disk."
    NO_VOLUMES = "Windows did not report the free space of any drive."
    NO_MEMORY = "Windows did not report how much memory is in use."
    HEALTH_UNREAD = "The health of {disks} could not be read."
    SPACE_UNREAD = "The free space of {drive} could not be read."


_DRIVE_LETTERS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ")


class ToolNote(str):
    """The text of one ``Note``, made only from the note and a count
    or a checked drive letter."""

    __slots__ = ()

    def __new__(
        cls,
        note: Note,
        count: int | None = None,
        drive: str | None = None,
    ) -> ToolNote:
        if type(note) is not Note:
            raise NotSafeError("a note is one of the tool's own notes")
        if note is Note.SPACE_UNREAD:
            if count is not None:
                raise NotSafeError("this note takes no count")
            if drive is not None and (
                type(drive) is not str or drive not in _DRIVE_LETTERS
            ):
                raise NotSafeError("this note takes one drive letter")
            where = f"drive {drive}:" if drive else "a drive"
            return super().__new__(cls, note.value.format(drive=where))
        if drive is not None:
            raise NotSafeError("this note takes no drive letter")
        if note is Note.HEALTH_UNREAD:
            if type(count) is not int or count < 1:
                raise NotSafeError("this note takes a whole count")
            disks = (
                "one disk"
                if count == 1
                else f"{count_words(count).lower()} disks"
            )
            return super().__new__(cls, note.value.format(disks=disks))
        if count is not None:
            raise NotSafeError("this note takes no count")
        return super().__new__(cls, note.value)


_STATUS_OF_SEVERITY = {
    Severity.OK: Status.OK,
    Severity.WARN: Status.WARN,
    Severity.BAD: Status.BAD,
}


@dataclass(frozen=True)
class CheckResult:
    """What one check found, or why it could not run: the raw result.

    This is what the rules build from records. ``notes`` are short
    sentences about the check itself rather than the PC, such as "it may
    have missed some entries", each a ``ToolNote``: one of the tool's
    own notes, never free text. A view never shows a raw result as it
    is; it converts it with ``Report.shown`` on every call.
    """

    name: str
    status: Status
    findings: tuple[Finding, ...] = ()
    reason: str = ""
    ok_line: str = ""
    notes: tuple[ToolNote, ...] = ()

    def __post_init__(self) -> None:
        # Copied into tuples, so a list the caller keeps changes nothing.
        object.__setattr__(self, "findings", tuple(self.findings))
        object.__setattr__(self, "notes", tuple(self.notes))
        if not all(type(note) is ToolNote for note in self.notes):
            raise NotSafeError("a note is one of the tool's own notes")

    @classmethod
    def from_findings(
        cls,
        name: str,
        findings: Iterable[Finding],
        ok_line: str,
        notes: Iterable[ToolNote] = (),
    ) -> CheckResult:
        """Build a result whose status is its worst finding."""
        ordered = sort_findings(findings)
        kept = tuple(notes)
        if not ordered:
            return cls(name, Status.OK, (), ok_line=ok_line, notes=kept)
        worst = max(ordered, key=lambda item: item.severity.value)
        return cls(
            name, _STATUS_OF_SEVERITY[worst.severity], ordered, notes=kept
        )

    def shown(self, hidden: bool) -> ShownResult:
        """This raw result as a view shows it; see ``Report.shown``.

        Only a raw ``CheckResult`` is converted: called on anything else
        it raises ``NotSafeError``.
        """
        return _convert(self, hidden)

    def with_note(self, note: Note) -> CheckResult:
        """The same result with the tool's ``note`` after its other notes."""
        if type(note) is not Note:
            raise NotSafeError("a note is one of the tool's own notes")
        return dataclasses.replace(
            self, notes=(*tuple(self.notes), ToolNote(note))
        )

    @classmethod
    def could_not_check(cls, name: str, reason: str) -> CheckResult:
        """Build the result for a check that could not run."""
        return cls(name, Status.COULD_NOT_CHECK, (), reason=reason)


class NotSafeError(TypeError):
    """Something other than a raw result was handed to a conversion."""


def _frozen_finding(item: Finding, key: tuple[int, ...]) -> Finding:
    """A copy of ``item`` that shares no list with the caller."""
    return Finding(
        severity=item.severity,
        title=item.title,
        found=item.found,
        means=item.means,
        do=tuple(item.do),
        latest=item.latest,
        key=key,
    )


def _shown(findings: Iterable[Finding], hidden: bool) -> tuple[Finding, ...]:
    """The findings a view shows: the named ones only when not ``hidden``."""
    shown: list[Finding] = []
    for place, item in enumerate(tuple(findings)):
        others = sort_findings(tuple(item.named))
        if not hidden and len(others) == 1:
            shown.append(_frozen_finding(others[0], (place,)))
        elif not hidden and others:
            shown += [
                _frozen_finding(other, (place, number))
                for number, other in enumerate(others)
            ]
        else:
            shown.append(_frozen_finding(item, (place,)))
    return tuple(shown)


@dataclass(frozen=True)
class ShownResult:
    """One result as a view shows it, built by ``Report.shown``.

    Not a ``CheckResult``: it cannot be converted again or handed to a
    view. It holds tuples only, copied when it was built. ``dropped``
    counts the older findings left out (see ``recent_only``), and
    ``dropped_problems`` how many of those are of the worst severity.
    The status is the check's own, whatever was dropped.
    """

    name: str
    status: Status
    findings: tuple[Finding, ...]
    reason: str
    ok_line: str
    notes: tuple[ToolNote, ...]
    dropped: int = 0
    dropped_problems: int = 0


def _as_utc(moment: datetime) -> datetime:
    """``moment`` with a zone: a time with none is read as UTC."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def is_recent(item: Finding, since: datetime | None) -> bool:
    """True when ``item`` is shown under the cutoff ``since``.

    A finding is recent when there is no cutoff, when it has no time
    (it is true now), when it is of severity OK, or when its latest
    time is at or after ``since``; a time later than the scan counts.
    """
    if since is None or item.latest is None or item.severity is Severity.OK:
        return True
    return _as_utc(item.latest) >= _as_utc(since)


def recent_only(result: ShownResult, since: datetime | None) -> ShownResult:
    """``result`` without its findings older than ``since``.

    Pure, and applied only to a result already converted for showing,
    so it never sees a name that hiding removed. Keys are kept as
    they are, so an open row stays tied to its finding.
    """
    kept = tuple(item for item in result.findings if is_recent(item, since))
    gone = [item for item in result.findings if not is_recent(item, since)]
    return dataclasses.replace(
        result,
        findings=kept,
        dropped=len(gone),
        dropped_problems=sum(
            1 for item in gone if item.severity is Severity.BAD
        ),
    )


def _convert(result: object, hidden: bool) -> ShownResult:
    """Raw result to shown result; anything else raises ``NotSafeError``."""
    if type(result) is not CheckResult:
        raise NotSafeError("only a raw check result can be converted")
    notes = tuple(result.notes)
    if not all(type(note) is ToolNote for note in notes):
        raise NotSafeError("a note is one of the tool's own notes")
    reason = result.reason
    if hidden and result.status is Status.COULD_NOT_CHECK:
        reason = HIDDEN_REASON
    return ShownResult(
        name=result.name,
        status=result.status,
        findings=_shown(result.findings, hidden),
        reason=reason,
        ok_line=result.ok_line,
        notes=notes,
    )


class _Lights:
    """The light and counts of a report, from its results' statuses."""

    results: tuple

    @property
    def light(self) -> Light:
        """Red if any check is bad, yellow if any warns, else green."""
        statuses = {result.status for result in self.results}
        if Status.BAD in statuses:
            return Light.RED
        if Status.WARN in statuses:
            return Light.YELLOW
        return Light.GREEN

    @property
    def checks_total(self) -> int:
        """How many checks the report holds."""
        return len(self.results)

    @property
    def checks_ran(self) -> int:
        """How many checks produced a verdict."""
        return sum(
            1
            for result in self.results
            if result.status is not Status.COULD_NOT_CHECK
        )

    @property
    def findings(self) -> tuple[Finding, ...]:
        """Every finding of every check, worst first, then newest first."""
        return sort_findings(
            item for result in self.results for item in result.findings
        )


@dataclass(frozen=True)
class Report(_Lights):
    """The raw results of all checks and the light they add up to.

    Each finding holds both texts: its own, made of the tool's words
    only, and the findings that name what it stands for
    (``Finding.named``). Views take this raw report and convert it
    themselves, on every call, with ``shown``.

    ``hidden`` is the choice "Hide personal details", made once when the
    report is built (``scan.build_report``) and read here by ``shown``,
    so no view is given it a second time.

    ``since`` is the cutoff for older findings, chosen in the same place
    (``scan.report_of``); ``None`` shows everything.
    """

    results: tuple[CheckResult, ...]
    hidden: bool = True
    since: datetime | None = None

    def shown(self) -> ShownReport:
        """The report as a view shows it, built now from raw results.

        With ``hidden`` (hiding on) each finding keeps its own text
        and loses its named findings, and a could-not-check reason is
        replaced by a fixed sentence. Then, as a separate step, the
        findings older than ``since`` are left out (``recent_only``).
        Every result must be a raw ``CheckResult``; anything else
        raises ``NotSafeError``. The result shares no list with this
        report.
        """
        if type(self) is not Report:
            raise NotSafeError("only a raw report can be converted")
        results = tuple(
            recent_only(_convert(item, self.hidden), self.since)
            for item in tuple(self.results)
        )
        return ShownReport(results, self.hidden)


def require_raw_report(report: object) -> Report:
    """Return ``report`` if it is a raw ``Report``.

    A view calls this before it shows anything: anything else, a shown
    report included, raises ``NotSafeError``.
    """
    if type(report) is not Report:
        raise NotSafeError("only a raw report can be shown")
    return report


@dataclass(frozen=True)
class ShownReport(_Lights):
    """A report as a view shows it, made only by ``Report.shown``.

    ``hidden`` says which view it was built for. It is not a ``Report``,
    so it cannot be converted again or handed to a view.
    """

    results: tuple[ShownResult, ...]
    hidden: bool

    @property
    def dropped(self) -> int:
        """How many older findings were left out, over every check."""
        return sum(result.dropped for result in self.results)

    @property
    def dropped_problems(self) -> int:
        """How many of the findings left out are problems."""
        return sum(result.dropped_problems for result in self.results)
