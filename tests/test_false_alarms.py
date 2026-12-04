"""Ticket 50: no false alarms on a healthy PC.

The words of a service finding say what Windows recorded (crashed,
failed to start, reported an error and stopped); one verified harmless
record is exempt; a crashed program in Windows' own folders is described
as a program that runs from a Windows folder, and only a name on the
fixed list of components as part of Windows. Levels are unchanged for
every input without an exempt record. The owner's real records of
2026-12-03 are the fixtures
(``owner_records``).
"""

from __future__ import annotations

import itertools
import tokenize
from datetime import datetime
from pathlib import Path

import owner_records as owner
import pytest
import test_scan
import test_views_agree
from builders import app_crash, app_hang, ok, service_failure, stamp
from identities import win

from streammedic import scan, serviceexemptions, servicenames
from streammedic.collectors import services as collector
from streammedic.model import Severity, Status
from streammedic.rules import crashes, services

DAY = 24 * 60  # minutes, for spacing records apart


def evaluate(records, hidden=True):
    return services.evaluate(ok(records)).shown(hidden=hidden)


def at(index: int) -> str:
    """A distinct time for record ``index``, hours apart (never paired)."""
    return stamp(1 + index // 20, index % 20)


def records_of(event_id: int, count: int, start: int = 0, name=None):
    name = name or "Example Service"
    return [
        {**service_failure(name, event_id=event_id), "time": at(start + i)}
        for i in range(count)
    ]


def with_detail(record: dict, detail: str, full_length=None) -> dict:
    """``record`` with its second property set as the collector returns it."""
    from builders import CAP, digest

    props = list(record["props"])
    lens = list(record["lens"])
    ids = list(record["ids"])
    props[1] = detail[:CAP]
    lens[1] = len(detail) if full_length is None else full_length
    ids[1] = digest(detail)
    return {**record, "props": props, "lens": lens, "ids": ids}


# --- the owner's PC: the table of the plan, both views, both modes ---------


def owner_scan():
    checks = test_scan.fake_checks(
        crashes=ok(owner.CRASH_RECORDS), services=ok(owner.SERVICE_RECORDS)
    )
    taken = datetime.fromisoformat(owner.TAKEN)
    return scan.Scan(checks, scan.collect_all(checks), taken)


def shown_check(name, hidden, show_all):
    report = scan.report_of(owner_scan(), hidden, show_all).shown()
    (result,) = [r for r in report.results if r.name == name]
    return result


UO_TITLE = "Update Orchestrator Service keeps reporting an error and stopping"
UO_FOUND = (
    "Update Orchestrator Service reported an error and stopped 3 times in "
    "the last 30 days, most recently on Dec 3, 2026."
)
AUDIO_TITLE = "Windows Audio keeps crashing"
AUDIO_FOUND = (
    "Windows Audio crashed 9 times in the last 30 days, most recently on "
    "Nov 23, 2026."
)
CLEANMGR_TITLE = "The Windows component cleanmgr.exe keeps crashing"
CLEANMGR_FOUND = (
    "cleanmgr.exe crashed 14 times in the last 30 days, most recently on "
    "Dec 3, 2026."
)


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
def test_owner_default_view_services(hidden):
    result = shown_check(services.NAME, hidden, show_all=False)
    assert [(f.severity, f.title, f.found) for f in result.findings] == [
        (Severity.WARN, UO_TITLE, UO_FOUND)
    ]
    # Windows Audio is older than seven days: hidden, counted as a problem.
    assert (result.dropped, result.dropped_problems) == (1, 1)


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
def test_owner_show_all_services(hidden):
    result = shown_check(services.NAME, hidden, show_all=True)
    assert [(f.severity, f.title, f.found) for f in result.findings] == [
        (Severity.BAD, AUDIO_TITLE, AUDIO_FOUND),
        (Severity.WARN, UO_TITLE, UO_FOUND),
    ]
    assert result.dropped == 0


@pytest.mark.parametrize("show_all", [False, True], ids=["recent", "all"])
@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
def test_owner_crashes_cleanmgr_is_a_windows_component(hidden, show_all):
    result = shown_check(crashes.NAME, hidden, show_all)
    assert [(f.severity, f.title, f.found) for f in result.findings] == [
        (Severity.WARN, CLEANMGR_TITLE, CLEANMGR_FOUND)
    ]
    (item,) = result.findings
    assert item.means.startswith("It is part of Windows")
    assert not any("maker's website, over" in step for step in item.do)


def test_owner_services_named_nowhere():
    for hidden, show_all in itertools.product((True, False), repeat=2):
        result = shown_check(services.NAME, hidden, show_all)
        text = " ".join(f.title + f.found for f in result.findings)
        for name in (
            owner.MAPS,
            owner.INSIGHTS,
            owner.EPIC,
            owner.STEAM,
            owner.DISCOVERY,
            "A service",
        ):
            assert name not in text, (name, hidden, show_all)


def test_owner_maps_records_alone_are_no_finding_at_all():
    result = services.evaluate(ok(owner.MAPS_RECORDS))
    assert result.status is Status.OK and result.findings == ()


def test_sandbox_records_give_only_the_luafv_failed_starts():
    for hidden in (True, False):
        (item,) = evaluate(owner.SANDBOX_RECORDS, hidden).findings
        subject = "A service" if hidden else owner.LUAFV
        assert item.severity is Severity.WARN
        assert item.title == f"{subject} keeps failing to start"
        assert item.found.startswith(f"{subject} failed to start 3 times")


def test_sandbox_maps_record_is_exempt():
    maps_only = [
        r for r in owner.SANDBOX_RECORDS if r["props"][0] == owner.MAPS
    ]
    assert len(maps_only) == 1
    many = [{**maps_only[0], "time": at(i)} for i in range(services.BAD_AT)]
    assert services.evaluate(ok(many)).findings == ()


# --- a real fault keeps its level ---------------------------------------


@pytest.mark.parametrize("event_id", [7023, 7024])
def test_eight_reported_errors_not_exempt_are_a_problem(event_id):
    records = records_of(event_id, services.BAD_AT, name=owner.ORCHESTRATOR)
    (item,) = evaluate(records).findings
    assert item.severity is Severity.BAD
    assert item.title == (
        "Update Orchestrator Service keeps reporting an error and stopping"
    )


def test_nine_crashes_are_a_problem_with_the_crashed_words():
    (item,) = evaluate(records_of(7031, 9, name=owner.AUDIO)).findings
    assert item.severity is Severity.BAD
    assert item.title == "Windows Audio keeps crashing"
    assert item.found.startswith("Windows Audio crashed 9 times")


def test_two_crashes_and_two_failed_starts_give_a_warning_with_both():
    records = records_of(7031, 2, name="Windows Audio")
    records += records_of(7000, 2, start=10, name="Windows Audio")
    (item,) = evaluate(records).findings
    assert item.severity is Severity.WARN
    assert item.title == "Windows Audio keeps stopping"
    assert item.found.startswith(
        "Windows Audio crashed 2 times and failed to start 2 times in the "
        "last 30 days"
    )


def test_two_timeout_and_failed_start_pairs_are_two_incidents():
    assert services.evaluate(ok(owner.STEAM_RECORDS)).findings == ()
    third = [
        {**r, "time": r["time"].replace("11-12", "11-20")}
        for r in owner.STEAM_RECORDS[2:]
    ]
    (item,) = evaluate(owner.STEAM_RECORDS + third).findings
    assert item.title == "Steam Client Service keeps failing to start"
    assert item.found.startswith(
        "Steam Client Service failed to start 3 times"
    )


# --- one kind per event number ------------------------------------------


def test_the_kind_of_a_record_is_decided_from_its_event_number():
    kinds = {e: services.record_kind(e) for e in collector.EVENT_IDS}
    assert kinds == {
        7000: services.Kind.DID_NOT_START,
        7009: services.Kind.DID_NOT_START,
        7023: services.Kind.REPORTED_ERROR,
        7024: services.Kind.REPORTED_ERROR,
        7031: services.Kind.CRASHED,
        7034: services.Kind.CRASHED,
    }
    for other in (7001, 7011, 7022, 0, None, "7031"):
        assert services.record_kind(other) is None


@pytest.mark.parametrize(
    "event_id,title,found",
    [
        (7031, "keeps crashing", "crashed 4 times"),
        (7034, "keeps crashing", "crashed 4 times"),
        (7000, "keeps failing to start", "failed to start 4 times"),
        (7009, "keeps failing to start", "failed to start 4 times"),
        (
            7023,
            "keeps reporting an error and stopping",
            "reported an error and stopped 4 times",
        ),
        (
            7024,
            "keeps reporting an error and stopping",
            "reported an error and stopped 4 times",
        ),
    ],
)
def test_the_words_follow_the_kind(event_id, title, found):
    for hidden in (True, False):
        (item,) = evaluate(records_of(event_id, 4), hidden).findings
        subject = "A service" if hidden else "Example Service"
        assert item.title == f"{subject} {title}"
        assert item.found.startswith(f"{subject} {found} in the last 30 days")


def test_the_reported_error_meaning_claims_no_restart():
    (item,) = evaluate(records_of(7023, 4)).findings
    assert item.means == (
        "The service reported an error and stopped. This matters if "
        "something that uses it is misbehaving."
    )
    (crash,) = evaluate(records_of(7031, 4)).findings
    assert crash.means == services._MEANS_ONE


def test_three_kinds_are_each_counted():
    records = records_of(7031, 2) + records_of(7000, 1, start=5)
    records += records_of(7023, 1, start=9)
    (item,) = evaluate(records).findings
    assert item.title == "A service keeps stopping"
    assert item.found.startswith(
        "A service crashed 2 times, failed to start once and reported an "
        "error and stopped once in the last 30 days"
    )


def test_several_unlisted_services_of_one_kind_use_its_words():
    records = records_of(7023, 3, name="Zeta Sync")
    records += records_of(7023, 8, start=20, name="Eta Sync")
    records += records_of(7023, 9, start=40, name="Theta Sync")
    findings = evaluate(records).findings
    assert [f.title for f in findings] == [
        "2 services keep reporting an error and stopping",
        "A service keeps reporting an error and stopping",
    ]
    assert findings[0].means == (
        "The services reported an error and stopped. This matters if "
        "something that uses them is misbehaving."
    )


def test_reinstall_is_not_offered_for_a_windows_service():
    def steps(name):
        (item,) = evaluate(records_of(7031, 4, name=name)).findings
        return " ".join(item.do)

    offer = "reinstall that software"
    assert offer not in steps("Windows Audio")
    assert offer not in steps("Update Orchestrator Service")
    assert offer in steps("Steam Client Service")
    assert offer in steps("Zeta Sync")


# --- levels: unchanged for every input without an exempt record ----------


def level_today(count: int) -> Status:
    """The level today's code gives a service with ``count`` incidents."""
    if count >= services.BAD_AT:
        return Status.BAD
    if count >= services.WARN_AT:
        return Status.WARN
    return Status.OK


@pytest.mark.parametrize("event_id", collector.EVENT_IDS)
def test_levels_for_each_kind_are_today_s(event_id):
    for count in range(11):
        status = evaluate(records_of(event_id, count)).status
        assert status is level_today(count), (event_id, count)


def test_levels_for_mixes_are_today_s():
    kinds = (7031, 7000, 7023, 7024, 7034)
    for first, second in itertools.combinations(kinds, 2):
        for a, b in itertools.product(range(11), repeat=2):
            records = records_of(first, a) + records_of(second, b, start=a)
            got = evaluate(records).status
            assert got is level_today(a + b), (first, a, second, b)


# --- the exemption: strict parsing, one service, one event --------------


def maps(detail, event_id=7023, name=owner.MAPS, full_length=None):
    record = owner.service_record("11-10T10:00", event_id, [name, "x"])
    return with_detail(record, detail, full_length)


def exempt(record) -> bool:
    many = [{**record, "time": at(i)} for i in range(services.BAD_AT)]
    return services.evaluate(ok(many)).status is Status.OK


def test_the_maps_record_is_exempt():
    assert exempt(maps("%%50"))
    # The same Win32 code in its HRESULT form (0x80070032).
    assert exempt(maps("%%2147942450"))


@pytest.mark.parametrize(
    "detail",
    ["50", "%%5", "%%50x", "", "%%050", "%% 50", "%%50 ", "x%%50", "%%-50"],
)
def test_other_values_are_not_exempt(detail):
    assert not exempt(maps(detail))


def test_a_clipped_value_is_not_exempt():
    assert not exempt(maps("%%50", full_length=200))
    assert not exempt(maps("%%50", full_length=3))


def test_the_code_for_another_service_is_not_exempt():
    assert not exempt(maps("%%50", name=owner.ORCHESTRATOR))
    assert not exempt(maps("%%50", name="Zeta Sync"))


def test_event_7024_with_the_code_is_not_exempt():
    assert not exempt(maps("%%50", event_id=7024))


def test_a_cut_service_name_is_not_exempt():
    record = maps("%%50")
    lens = list(record["lens"])
    lens[0] = 500
    assert not exempt({**record, "lens": lens})


@pytest.mark.parametrize(
    "detail,code",
    [
        ("%%50", 50),
        ("%%2147942450", 50),
        ("%%2147943515", 1115),
        ("%%2149884192", 2149884192),
        ("%%0", 0),
        ("%%4294967295", 4294967295),
        ("%%4294967296", None),
        ("%%50x", None),
        ("%%", None),
        ("%%٥٠", None),
        (None, None),
        (50, None),
    ],
)
def test_the_error_code_is_read_strictly(detail, code):
    record = maps("%%50")
    record = {**record, "props": [record["props"][0], detail]}
    if isinstance(detail, str):
        record["lens"] = [record["lens"][0], len(detail)]
    assert services.error_code(record) == code


# --- the exemption table: one home, evidence, Windows services only -----

TABLE_SOURCE = Path(serviceexemptions.__file__)


def rows_without_evidence(source: str) -> list[int]:
    """Line numbers of table rows with no evidence comment just above."""
    lines = source.splitlines()
    missing = []
    for number, line in enumerate(lines):
        if not line.strip().startswith("Exemption("):
            continue
        above = []
        index = number - 1
        while index >= 0 and lines[index].strip().startswith("#"):
            above.append(lines[index].strip().lstrip("#").strip())
            index -= 1
        text = " ".join(reversed(above))
        if "Evidence:" not in text or len(text.split("Evidence:", 1)[1]) < 20:
            missing.append(number + 1)
    return missing


def test_every_row_has_an_evidence_comment():
    source = TABLE_SOURCE.read_text(encoding="utf-8")
    rows = [
        line
        for line in source.splitlines()
        if line.strip().startswith("Exemption(")
    ]
    assert len(rows) == len(serviceexemptions.EXEMPTIONS)
    assert rows_without_evidence(source) == []


def test_the_evidence_check_fails_for_a_row_without_one():
    row = '    Exemption("Downloaded Maps Manager", ERROR_STOP_EVENT, 50),'
    assert rows_without_evidence(f"X = (\n{row}\n)") == [2]
    comment = "    # Evidence: eleven records on a real PC, 2026-12-03."
    assert rows_without_evidence(f"X = (\n{comment}\n{row}\n)") == []


def test_every_row_names_a_windows_service_and_event_7023():
    assert serviceexemptions.EXEMPTIONS
    for row in serviceexemptions.EXEMPTIONS:
        assert row.service in servicenames.WINDOWS_SERVICES, row
        assert row.event == collector.ERROR_STOP_EVENT == 7023, row
        assert isinstance(row.code, int) and 0 <= row.code <= 0xFFFF, row


def test_the_first_row_is_the_maps_record():
    assert serviceexemptions.EXEMPTIONS[0] == serviceexemptions.Exemption(
        "Downloaded Maps Manager", 7023, 50
    )


def test_the_table_has_one_home():
    root = Path(services.__file__).parents[1]
    homes = [
        path.relative_to(root).as_posix()
        for path in sorted(root.rglob("*.py"))
        if "Exemption(" in path.read_text(encoding="utf-8")
    ]
    assert homes == ["serviceexemptions.py"]


def test_the_rules_write_no_service_name_of_the_table():
    path = Path(services.__file__)
    with path.open("rb") as handle:
        strings = [
            t.string
            for t in tokenize.tokenize(handle.readline)
            if t.type == tokenize.STRING
        ]
    for row in serviceexemptions.EXEMPTIONS:
        assert not any(row.service in s for s in strings)


# --- a program that runs from a Windows folder (review R3-6) -------------
#
# The folder says where a program ran, not who made it: only a name on the
# fixed list of Windows components is called part of Windows.

SYSTEM32 = win("C:", "Windows", "System32")
FOLDER_MEANS = (
    "It runs from one of Windows' own folders. It may be part of Windows or "
    "a helper installed by a device's maker."
)
FOLDER_MEANS_MANY = (
    "They run from Windows' own folders. Each may be part of Windows or a "
    "helper installed by a device's maker."
)


def folder_steps(which):
    return (
        "Install any waiting Windows updates, then restart the PC.",
        "Update the drivers and software of your devices from their makers' "
        "websites.",
        "Look at the Services results in this report. A service that keeps "
        f"stopping can make {which} fail.",
    )


def system_crashes(name, count=6, make=app_crash):
    return [
        {**make(win(SYSTEM32, name), day), "system": True}
        for day in range(1, count + 1)
    ]


def test_an_unlisted_program_in_system32_runs_from_a_windows_folder():
    result = crashes.evaluate(ok(system_crashes("zqhelper.exe")))
    (hidden,) = result.shown(hidden=True).findings
    assert (
        hidden.title
        == "A program that runs from a Windows folder keeps crashing"
    )
    assert hidden.found.startswith(
        "A program that runs from a Windows folder crashed 6 times"
    )
    assert hidden.means == FOLDER_MEANS
    assert hidden.do == folder_steps("this program")
    assert "zqhelper" not in str(result.shown(hidden=True))
    (named,) = result.shown(hidden=False).findings
    assert named.title == (
        "The program zqhelper.exe, which runs from a Windows folder, keeps "
        "crashing"
    )
    assert named.found.startswith("zqhelper.exe crashed 6 times")
    assert named.means == FOLDER_MEANS
    for item in (hidden, named):
        assert "component" not in item.title
        assert not item.means.startswith("It is part of Windows")


def test_a_freezing_program_in_a_windows_folder_has_the_freezing_form():
    records = system_crashes("zqhelper.exe", make=app_hang)
    (hidden,) = crashes.evaluate(ok(records)).shown(hidden=True).findings
    assert (
        hidden.title
        == "A program that runs from a Windows folder keeps freezing"
    )
    assert hidden.found.startswith(
        "A program that runs from a Windows folder stopped responding 6 times"
    )


def test_two_unlisted_programs_in_windows_folders_are_one_nameless_finding():
    records = system_crashes("zqhelper.exe") + system_crashes("zqother.exe")
    result = crashes.evaluate(ok(records))
    (hidden,) = result.shown(hidden=True).findings
    assert hidden.title == (
        "2 programs that run from a Windows folder keep crashing or freezing"
    )
    assert hidden.found.startswith(
        "2 programs that run from a Windows folder crashed or stopped "
        "responding 12 times in all"
    )
    assert hidden.means == FOLDER_MEANS_MANY
    assert hidden.do == folder_steps("these programs")
    named = result.shown(hidden=False).findings
    assert sorted(item.title for item in named) == [
        "The program zqhelper.exe, which runs from a Windows folder, keeps "
        "crashing",
        "The program zqother.exe, which runs from a Windows folder, keeps "
        "crashing",
    ]


def test_a_listed_application_in_a_windows_folder_is_named_with_its_place():
    result = crashes.evaluate(ok(system_crashes("chrome.exe")))
    (hidden,) = result.shown(hidden=True).findings
    assert hidden.title == (
        "The program chrome.exe, which runs from a Windows folder, keeps "
        "crashing"
    )
    assert hidden.means == FOLDER_MEANS


def test_a_listed_component_keeps_the_component_words():
    (item,) = crashes.evaluate(ok(system_crashes("cleanmgr.exe"))).findings
    assert item.title == "The Windows component cleanmgr.exe keeps crashing"
    assert item.means.startswith("It is part of Windows")


def test_the_nameless_part_of_windows_sentences_are_gone():
    text = Path(crashes.__file__).read_text(encoding="utf-8")
    for old in ("A part of Windows", "parts of Windows", "They are part of"):
        assert old not in text, old


def test_the_same_program_outside_windows_folders_is_a_program():
    records = [{**r, "system": False} for r in system_crashes("zqhelper.exe")]
    (hidden,) = crashes.evaluate(ok(records)).shown(hidden=True).findings
    assert hidden.title == "A program keeps crashing"


def test_a_tool_in_system32_stays_a_tool():
    (item,) = crashes.evaluate(ok(system_crashes("cmd.exe"))).findings
    assert item.title == "Tools run by other programs keep failing"


def nameless_folder_program_scan():
    checks = test_scan.fake_checks(crashes=ok(system_crashes("zqhelper.exe")))
    return scan.Scan(checks, scan.collect_all(checks))


def test_a_program_in_a_windows_folder_is_nameless_in_both_views(qapp):
    finished = nameless_folder_program_scan()
    in_window, on_screen = test_views_agree.window_texts(qapp, finished, True)
    in_text, printed = test_views_agree.text_mode(finished, True)
    assert in_window == in_text
    assert (
        "A program that runs from a Windows folder keeps crashing" in in_text
    )
    for shown in (on_screen, printed):
        assert "zqhelper" not in shown
