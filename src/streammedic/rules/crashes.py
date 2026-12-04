"""Rules for the crashes check.

Blue screens, unexpected shutdowns, and applications that crash or
freeze again and again. Records come from the crashes collector.

Each finding's own text names a program only by the spelling of the
fixed list in ``programkind``; any other program is "a program". The
findings that name each program as Windows gives it are kept apart, in
``Finding.named``, and shown only with hiding off. A folder in the
event is used only to tell a Windows component from a program of the
same name, and is never shown.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from datetime import datetime

from streammedic.collectors.crashes import (
    APP_CRASH_EVENT,
    APP_HANG_EVENT,
    BLUE_SCREEN_EVENT,
    DIRTY_SHUTDOWN_EVENT,
    KERNEL_POWER_EVENT,
)
from streammedic.model import CheckResult, Finding, Severity
from streammedic.programkind import (
    Kind,
    in_system_folder,
    kind_by_place,
    known_program,
)
from streammedic.powershell import PsResult
from streammedic.rules._common import (
    LOOK_BACK_DAYS,
    clean_text,
    counted,
    format_date,
    in_all,
    latest_of,
    listed,
    most_recently,
    name_digest,
    parse_time,
    times,
    too_long_length,
    whole_number,
)
from streammedic.rules.incidents import incidents

NAME = "Crashes"
# Said only when no crash, freeze or shutdown was recorded at all.
OK_LINE = f"No crashes in the last {LOOK_BACK_DAYS} days."
# Said when some were recorded, each below its warning threshold.
BELOW_WARNING_LINE = (
    f"At least one crash or freeze was recorded in the last {LOOK_BACK_DAYS} "
    "days, below the warning level."
)

# Only these sources log a blue screen as event 1001 in the System log.
# Other sources use the same number for unrelated things (compared in
# lower case).
BLUE_SCREEN_PROVIDERS = frozenset(
    {"microsoft-windows-wer-systemerrorreporting", "bugcheck"}
)
# Each other event is matched by its number and its source together:
# other sources use the same numbers for unrelated things (event 41
# from the Hyper-V hypervisor is a launch failure, not a shutdown).
# Sources are compared in lower case.
SHUTDOWN_PROVIDERS = {
    KERNEL_POWER_EVENT: "microsoft-windows-kernel-power",
    DIRTY_SHUTDOWN_EVENT: "eventlog",
}
APP_PROVIDERS = {
    APP_CRASH_EVENT: "application error",
    APP_HANG_EVENT: "application hang",
}

# Unexpected shutdowns: this many or more is a warning, then bad.
SHUTDOWN_WARN_AT = 1
SHUTDOWN_BAD_AT = 3
# Records of different kinds this close together are one incident
# (see ``incidents``), and a shutdown in an incident with a blue
# screen belongs to that blue screen.
SHUTDOWN_MERGE_MINUTES = 10
# The kind of a blue-screen record is this tag and its source; the kind
# of a shutdown record is its event number.
BLUE_SCREEN_KIND = "blue screen"
# One application crashing or freezing this many times is a warning.
APP_REPEAT_AT = 5
# Only the worst few Windows components and applications are shown.
# Tools other programs run are always one combined finding on top.
MAX_APP_FINDINGS = 3


@dataclass
class _AppTally:
    """Crashes and freezes seen for one application."""

    name: str
    known: str | None
    kind: Kind
    crashes: list[datetime] = field(default_factory=list)
    hangs: list[datetime] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.crashes) + len(self.hangs)

    @property
    def latest(self) -> datetime:
        return max(self.crashes + self.hangs)


def _app_name(value: object) -> tuple[str | None, str, str | None]:
    """The program's file name, cleaned and as given, and its folder.

    ``value`` is the ``app`` field the collector made from the event's
    path property (a different property for each event number), which
    reads the same in every display language, unlike the message text.
    Only the last part of a path is the name; the folder before it is
    None when the value gives none. An empty name is "" (shown as "a program"),
    and None only when the property is not text at all.
    """
    if not isinstance(value, str):
        return None, "", None
    parts = re.split(r"[\\/]", value)
    folder = chr(92).join(parts[:-1]) if len(parts) > 1 else None
    return clean_text(parts[-1]) or "", parts[-1], folder


def _in_system(record: dict, folder: str | None) -> bool | None:
    """Whether the program ran from Windows' own folder, if known.

    The collector says so in ``system`` (True or False), worked out from
    the event's path inside PowerShell. Without it, a folder in ``app``
    decides; with neither, it is not known (None).
    """
    system = record.get("system")
    if isinstance(system, bool):
        return system
    if folder is not None:
        return in_system_folder(folder)
    return None


def _source(record: dict) -> str:
    provider = record.get("provider")
    return provider.strip().lower() if isinstance(provider, str) else ""


def _in_log(record: dict, name: str) -> bool:
    """True when the record is from log ``name`` or names no log."""
    log = record.get("log")
    return not isinstance(log, str) or log.lower() == name


def _blue_screen_finding(moments: list[datetime]) -> Finding:
    count = len(moments)
    noun = "blue screen" if count == 1 else "blue screens"
    return Finding(
        severity=Severity.BAD,
        title="Windows crashed with a blue screen",
        found=(
            f"{count} {noun} in the last {LOOK_BACK_DAYS} days"
            f"{most_recently(latest_of(moments))}."
        ),
        means=(
            "Windows stopped itself to protect the PC. A faulty driver, "
            "failing hardware or overheating is the usual cause."
        ),
        do=(
            "Install any waiting Windows updates, then restart the PC.",
            "Update the graphics driver from the maker's website.",
            "Make sure the PC's vents and fans are clear of dust.",
            "If blue screens keep coming, take the PC to a repair shop "
            "to test its memory and drives.",
        ),
        latest=latest_of(moments),
    )


def _recorded_on(moment: datetime | None) -> str:
    """The tail of a sentence naming the day the latest shutdown was logged.

    Windows writes that record at the next start, so it can be a day
    after the shutdown itself.
    """
    if moment is None:
        return ""
    return f", most recently recorded on {format_date(moment)}"


def _shutdown_finding(count: int, moments: list[datetime]) -> Finding:
    severity = Severity.BAD if count >= SHUTDOWN_BAD_AT else Severity.WARN
    return Finding(
        severity=severity,
        title="The PC shut down without warning",
        found=(
            f"Windows shut down unexpectedly {times(count)} in the last "
            f"{LOOK_BACK_DAYS} days{_recorded_on(latest_of(moments))}."
        ),
        means=(
            "The PC lost power or froze before it could shut down "
            "properly. A weak power supply, a loose power cable or "
            "overheating is the usual cause."
        ),
        do=(
            "Check that the power cable and any power strip are plugged "
            "in firmly.",
            "Make sure the PC's vents and fans are clear of dust.",
            "Install any waiting Windows updates and graphics driver "
            "updates.",
            "If it keeps happening, take the PC to a repair shop to "
            "test its power supply.",
        ),
        latest=latest_of(moments),
    )


def _what_happened(tally: _AppTally) -> tuple[str, str]:
    """The parts of the sentence, and the verb for the title."""
    parts = []
    if tally.crashes:
        parts.append(f"crashed {times(len(tally.crashes))}")
    if tally.hangs:
        parts.append(f"stopped responding {times(len(tally.hangs))}")
    if not tally.hangs:
        verb = "crashing"
    elif not tally.crashes:
        verb = "freezing"
    else:
        verb = "crashing or freezing"
    return " and ".join(parts), verb


_APP_MEANS = (
    "This program is unstable on this PC. Work in it can be "
    "lost when it closes."
)
_APP_STEPS = (
    "Restart the PC, then open the program again.",
    "Install the latest version of the program from the maker's "
    "website, over the existing one.",
    "Check whether it has add-ons or plug-ins, and turn the "
    "newest ones off one at a time.",
    "Update the graphics driver from the maker's website.",
)


def _app_finding(tally: _AppTally, name: str | None) -> Finding:
    """One program by ``name``, or "a program" when it is None."""
    parts, verb = _what_happened(tally)
    title = f"The program {name}" if name else "A program"
    subject = name or "A program"
    return Finding(
        severity=Severity.WARN,
        title=f"{title} keeps {verb}",
        found=(
            f"{subject} {parts} in the last {LOOK_BACK_DAYS} days"
            f"{most_recently(tally.latest)}."
        ),
        means=_APP_MEANS,
        do=_APP_STEPS,
        latest=tally.latest,
    )


def _unknown_apps_finding(tallies: list[_AppTally]) -> Finding:
    """Several unlisted programs, without names."""
    total = sum(t.total for t in tallies)
    latest = max(t.latest for t in tallies)
    return Finding(
        severity=Severity.WARN,
        title=f"{len(tallies)} programs keep crashing or freezing",
        found=(
            f"{len(tallies)} programs crashed or stopped responding "
            f"{in_all(total)} in the last {LOOK_BACK_DAYS} days"
            f"{most_recently(latest)}."
        ),
        means=(
            "These programs are unstable on this PC. Work in them can be "
            "lost when they close."
        ),
        do=_APP_STEPS,
        latest=latest,
    )


def _component_finding(tally: _AppTally, name: str) -> Finding:
    """One Windows component, by ``name``: always a name on the list."""
    parts, verb = _what_happened(tally)
    return Finding(
        severity=Severity.WARN,
        title=f"The Windows component {name} keeps {verb}",
        found=(
            f"{name} {parts} in the last {LOOK_BACK_DAYS} days"
            f"{most_recently(tally.latest)}."
        ),
        means=(
            "It is part of Windows, not a program you "
            "installed. A missing Windows update, a faulty driver or a "
            "failing service is the usual cause."
        ),
        do=(
            "Install any waiting Windows updates, then restart the PC.",
            "Look at the Services results in this report. A service that "
            "keeps stopping can make this part of Windows fail.",
            "Update the graphics driver from the maker's website.",
        ),
        latest=tally.latest,
    )


# A program that ran from a Windows folder but is not on the fixed list
# of components: where it runs, in one place for every sentence.
_IN_WINDOWS_FOLDER = "runs from a Windows folder"
_IN_WINDOWS_FOLDERS = "run from a Windows folder"


def _folder_steps(which: str) -> tuple[str, ...]:
    """Steps that fit a part of Windows and a maker's helper alike."""
    return (
        "Install any waiting Windows updates, then restart the PC.",
        "Update the drivers and software of your devices from their "
        "makers' websites.",
        "Look at the Services results in this report. A service that keeps "
        f"stopping can make {which} fail.",
    )


def _folder_program_finding(tally: _AppTally, name: str | None) -> Finding:
    """One program in a Windows folder, by ``name`` or without one."""
    parts, verb = _what_happened(tally)
    if name:
        title = f"The program {name}, which {_IN_WINDOWS_FOLDER},"
        subject = name
    else:
        title = subject = f"A program that {_IN_WINDOWS_FOLDER}"
    return Finding(
        severity=Severity.WARN,
        title=f"{title} keeps {verb}",
        found=(
            f"{subject} {parts} in the last {LOOK_BACK_DAYS} days"
            f"{most_recently(tally.latest)}."
        ),
        means=(
            "It runs from one of Windows' own folders. It may be part of "
            "Windows or a helper installed by a device's maker."
        ),
        do=_folder_steps("this program"),
        latest=tally.latest,
    )


def _unknown_folder_programs_finding(tallies: list[_AppTally]) -> Finding:
    """Several unlisted programs in Windows folders, without names."""
    total = sum(t.total for t in tallies)
    latest = max(t.latest for t in tallies)
    many = f"{len(tallies)} programs that {_IN_WINDOWS_FOLDERS}"
    return Finding(
        severity=Severity.WARN,
        title=f"{many} keep crashing or freezing",
        found=(
            f"{many} crashed or stopped responding {in_all(total)} in the "
            f"last {LOOK_BACK_DAYS} days{most_recently(latest)}."
        ),
        means=(
            "They run from Windows' own folders. Each may be part of Windows "
            "or a helper installed by a device's maker."
        ),
        do=_folder_steps("these programs"),
        latest=latest,
    )


def _safe_tools(ordered: list[_AppTally]) -> str:
    """The tools list with listed names only."""
    shown = [t for t in ordered if t.known]
    rest = [t for t in ordered if not t.known]
    entries = [counted(t.known, t.total) for t in shown]
    if len(rest) > 1:
        other = "other " if entries else ""
        total = in_all(sum(t.total for t in rest))
        entries.append(f"{len(rest)} {other}tools, {total}")
    elif rest:
        one = "another tool" if entries else "a tool"
        entries.append(f"{one}, {times(rest[0].total)}")
    return listed(entries)


def _tools_finding(tallies: list[_AppTally], safe: bool) -> Finding:
    if safe:
        ordered = sorted(tallies, key=lambda t: (-t.total, t.known or ""))
        names = _safe_tools(ordered)
    else:
        ordered = sorted(tallies, key=lambda t: (-t.total, t.name.lower()))
        names = listed([counted(t.name, t.total) for t in ordered])
    latest = max(t.latest for t in tallies)
    return Finding(
        severity=Severity.WARN,
        title="Tools run by other programs keep failing",
        found=(
            f"In the last {LOOK_BACK_DAYS} days these tools crashed or "
            f"stopped responding: {names}{most_recently(latest)}."
        ),
        means=(
            "Other programs and scripts start these tools to do a job. "
            "When one fails, the cause is usually the script or job it "
            "was given, not the PC."
        ),
        do=(
            "Note what was running when it failed, such as a script, a "
            "game or a video job.",
            "If it keeps happening, update the tool to its newest version.",
        ),
        latest=latest,
    )


def _program_findings(tallies: list[_AppTally]) -> list[Finding]:
    """Components and programs: own text by listed names, and named."""
    findings = []
    unknown = []
    for tally in tallies:
        if tally.kind is Kind.WINDOWS and tally.known:
            make = _component_finding
        elif tally.kind is Kind.WINDOWS_FOLDER and tally.known:
            make = _folder_program_finding
        elif tally.known:
            make = _app_finding
        else:
            unknown.append(tally)
            continue
        findings.append(
            dataclasses.replace(
                make(tally, tally.known), named=(make(tally, tally.name),)
            )
        )
    # Unlisted programs in Windows folders and other unlisted programs are
    # one nameless finding each; the named findings are kept for hiding
    # off. A Windows component is always on the list, so never unknown.
    for in_folder, one, many in (
        (True, _folder_program_finding, _unknown_folder_programs_finding),
        (False, _app_finding, _unknown_apps_finding),
    ):
        group = [
            t for t in unknown if (t.kind is Kind.WINDOWS_FOLDER) is in_folder
        ]
        if not group:
            continue
        safe = one(group[0], None) if len(group) == 1 else many(group)
        named = tuple(one(t, t.name) for t in group)
        findings.append(dataclasses.replace(safe, named=named))
    return findings


def _is_blue_screen(kind: object) -> bool:
    return isinstance(kind, tuple) and kind[0] == BLUE_SCREEN_KIND


def _incident_moments(
    records: list[tuple[object, datetime]],
) -> tuple[list[datetime], list[datetime]]:
    """The moment of each blue screen and of each other shutdown.

    An incident with a blue-screen record is a blue screen, dated by
    its last blue-screen record; any other incident is an unexpected
    shutdown, dated by its last record.
    """
    screens: list[datetime] = []
    shutdowns: list[datetime] = []
    for group in incidents(records, SHUTDOWN_MERGE_MINUTES):
        seen = [moment for kind, moment in group if _is_blue_screen(kind)]
        if seen:
            screens.append(seen[-1])
        else:
            shutdowns.append(group[-1][1])
    return screens, shutdowns


def _add_app_record(
    apps: dict, record: dict, event_id: int, moment: datetime
) -> None:
    """Count one crash or freeze record towards its application."""
    if _source(record) != APP_PROVIDERS[event_id] or not _in_log(
        record, "application"
    ):
        return
    name, raw, folder = _app_name(record.get("app"))
    if name is None:
        return
    identity = name_digest(record.get("app_id"))
    length = whole_number(record.get("app_len"))
    if identity is None or length is None:
        return
    cut = too_long_length(length)
    # A cut name is unlisted and of no listed kind.
    in_system = _in_system(record, folder)
    # A cut name is of no listed kind; when it ran from Windows' own
    # folders it is a program in a Windows folder.
    kind = kind_by_place("" if cut else raw, in_system)
    known = None if cut else known_program(raw)
    # Keyed by the digest the collector made of the whole, exact name, and
    # by where it ran from (a component name in another folder is another
    # program).
    tally = apps.setdefault((identity, kind), _AppTally(name, known, kind))
    if event_id == APP_CRASH_EVENT:
        tally.crashes.append(moment)
    else:
        tally.hangs.append(moment)


def _read_records(
    records: list,
) -> tuple[list[tuple[object, datetime]], dict[tuple, _AppTally]]:
    """Split the records into stop records and per-application tallies."""
    stops: list[tuple[object, datetime]] = []
    apps: dict[tuple, _AppTally] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        event_id = whole_number(record.get("id"))
        moment = parse_time(record.get("time"))
        if event_id is None or moment is None:
            continue
        source = _source(record)
        if event_id == BLUE_SCREEN_EVENT:
            if source in BLUE_SCREEN_PROVIDERS and _in_log(record, "system"):
                stops.append(((BLUE_SCREEN_KIND, source), moment))
        elif event_id in SHUTDOWN_PROVIDERS:
            if source == SHUTDOWN_PROVIDERS[event_id] and _in_log(
                record, "system"
            ):
                stops.append((event_id, moment))
        elif event_id in APP_PROVIDERS:
            _add_app_record(apps, record, event_id, moment)
    return stops, apps


def _stop_findings(stops: list[tuple[object, datetime]]) -> list[Finding]:
    """Blue screens and unexpected shutdowns, each incident counted once."""
    findings = []
    screens, shutdowns = _incident_moments(stops)
    if screens:
        findings.append(_blue_screen_finding(screens))
    if len(shutdowns) >= SHUTDOWN_WARN_AT:
        findings.append(_shutdown_finding(len(shutdowns), shutdowns))
    return findings


def _chosen(ordered: list[_AppTally]) -> list[_AppTally]:
    """The programs that become findings, from ``ordered`` (by count).

    The first ``MAX_APP_FINDINGS`` are chosen, except that the program
    with the newest crash takes the last place when it is not already
    chosen. So the report, which may show only recent results, always
    keeps the most recent repeat crasher; no clock is read here.
    """
    chosen = ordered[:MAX_APP_FINDINGS]
    if not chosen:
        return chosen
    newest = max(ordered, key=lambda t: t.latest)
    if all(t.latest < newest.latest for t in chosen):
        chosen = chosen[:-1] + [newest]
    return chosen


def _app_findings(apps: dict[tuple, _AppTally]) -> list[Finding]:
    """Programs that crash or freeze again and again, and their tools."""
    repeat = [t for t in apps.values() if t.total >= APP_REPEAT_AT]
    tools = [t for t in repeat if t.kind is Kind.TOOL]
    others = [t for t in repeat if t.kind is not Kind.TOOL]
    # Ties are broken by the listed name first, so which programs are
    # shown never depends on an unlisted name.
    others.sort(
        key=lambda t: (
            -t.total,
            -t.latest.timestamp(),
            -len(t.crashes),
            t.known is None,
            t.known or "",
            t.name,
        )
    )
    findings = _program_findings(_chosen(others))
    if tools:
        findings.append(
            dataclasses.replace(
                _tools_finding(tools, safe=True),
                named=(_tools_finding(tools, safe=False),),
            )
        )
    return findings


def evaluate(collected: PsResult) -> CheckResult:
    """Turn the crashes collector's result into findings."""
    if not collected.ok:
        return CheckResult.could_not_check(NAME, collected.reason)
    stops, apps = _read_records(collected.records)
    findings = _stop_findings(stops) + _app_findings(apps)
    ok_line = BELOW_WARNING_LINE if apps or stops else OK_LINE
    return CheckResult.from_findings(NAME, findings, ok_line)
