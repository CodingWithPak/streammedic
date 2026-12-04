"""Crashes rules: blue screens, unexpected shutdowns, repeat offenders."""

import pytest
from builders import (
    all_texts,
    app_crash,
    app_hang,
    blue_screen,
    crash_event,
    ok,
)

from streammedic.model import Severity, Status
from streammedic.powershell import could_not_check
from streammedic.rules import crashes


def evaluate(collected):
    """The rule's result as a view shows it with hiding off."""
    return crashes.evaluate(collected).shown(hidden=False)


def shutdowns(count):
    """``count`` separate unexpected shutdowns, a day apart."""
    return [crash_event(41, day=day) for day in range(1, count + 1)]


def app_events(count, name="example.exe"):
    return [app_crash(name, day=1 + i % 25, hour=i % 20) for i in range(count)]


def test_empty_records_is_ok_with_the_all_good_line():
    result = evaluate(ok([]))
    assert result.status is Status.OK
    assert result.ok_line == "No crashes in the last 30 days."
    assert result.findings == ()


def test_could_not_check_carries_the_reason():
    result = evaluate(could_not_check("Access was denied"))
    assert result.status is Status.COULD_NOT_CHECK
    assert result.reason == "Access was denied"
    assert result.findings == ()


def test_one_blue_screen_is_bad():
    result = evaluate(ok([blue_screen(day=12)]))
    assert result.status is Status.BAD
    (item,) = result.findings
    assert item.severity is Severity.BAD
    assert "blue screen" in item.title.lower()
    assert "Nov 12, 2026" in item.found


def test_blue_screen_count_is_in_found():
    result = evaluate(ok([blue_screen(day=3), blue_screen(day=9)]))
    assert "2 blue screens" in result.findings[0].found


def test_one_blue_screen_logged_by_two_sources_counts_once():
    records = [
        blue_screen(day=12, hour=8, minute=0),
        blue_screen(day=12, hour=8, minute=3, provider="BugCheck"),
    ]
    (item,) = evaluate(ok(records)).findings
    assert "1 blue screen " in item.found


def test_blue_screens_far_apart_count_separately():
    records = [blue_screen(day=12, hour=8), blue_screen(day=12, hour=11)]
    (item,) = evaluate(ok(records)).findings
    assert "2 blue screens" in item.found


def test_a_system_1001_from_another_source_is_not_a_blue_screen():
    other = crash_event(1001, day=12, log="System")
    assert other["provider"] not in crashes.BLUE_SCREEN_PROVIDERS
    assert evaluate(ok([other])).status is Status.OK


def test_only_the_blue_screen_source_counts_beside_a_stray_1001():
    records = [
        blue_screen(day=12, hour=8),
        crash_event(1001, day=12, hour=10, log="System"),
    ]
    (item,) = evaluate(ok(records)).findings
    assert "1 blue screen " in item.found


def test_application_log_1001_is_not_a_blue_screen():
    record = blue_screen()
    record["log"] = "Application"
    assert evaluate(ok([record])).status is Status.OK


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (0, Status.OK),
        (crashes.SHUTDOWN_WARN_AT - 1, Status.OK),
        (crashes.SHUTDOWN_WARN_AT, Status.WARN),
        (crashes.SHUTDOWN_BAD_AT - 1, Status.WARN),
        (crashes.SHUTDOWN_BAD_AT, Status.BAD),
        (crashes.SHUTDOWN_BAD_AT + 1, Status.BAD),
    ],
)
def test_unexpected_shutdown_thresholds(count, expected):
    result = evaluate(ok(shutdowns(count)))
    assert result.status is expected


def test_shutdown_thresholds_are_one_and_three():
    assert crashes.SHUTDOWN_WARN_AT == 1
    assert crashes.SHUTDOWN_BAD_AT == 3


def test_two_shutdown_events_for_one_incident_count_once():
    pair = [crash_event(41, day=5, hour=8), crash_event(6008, day=5, hour=8)]
    result = evaluate(ok(pair))
    assert result.status is Status.WARN
    assert "once" in result.findings[0].found


def test_shutdown_next_to_a_blue_screen_is_not_counted_again():
    records = [
        blue_screen(day=5, hour=8),
        crash_event(41, day=5, hour=8),
    ]
    result = evaluate(ok(records))
    assert [f.severity for f in result.findings] == [Severity.BAD]
    assert "blue screen" in result.findings[0].title.lower()


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (crashes.APP_REPEAT_AT - 1, Status.OK),
        (crashes.APP_REPEAT_AT, Status.WARN),
        (crashes.APP_REPEAT_AT + 1, Status.WARN),
    ],
)
def test_repeat_application_thresholds(count, expected):
    result = evaluate(ok(app_events(count)))
    assert result.status is expected


def test_application_repeat_threshold_is_five():
    assert crashes.APP_REPEAT_AT == 5


def test_crashes_and_hangs_of_one_application_add_up():
    records = [app_crash("alpha.exe", day=d) for d in (1, 2, 3)]
    records += [app_hang("alpha.exe", day=d) for d in (4, 5)]
    result = evaluate(ok(records))
    (item,) = result.findings
    assert "alpha.exe" in item.title
    assert "3 times" in item.found and "2 times" in item.found


def test_application_names_match_regardless_of_case_and_folder():
    folder = "\\".join(["Example", "Folder", "Alpha.exe"])
    records = [
        app_crash(folder, day=1),
        app_crash("alpha.EXE", day=2),
        app_crash("alpha.exe", day=3),
        app_hang("Alpha.exe", day=4),
        app_hang("alpha.exe", day=5),
    ]
    result = evaluate(ok(records))
    assert len(result.findings) == 1
    assert "Folder" not in result.findings[0].found


def test_one_finding_per_application_and_only_the_three_worst():
    records = []
    for name, count in [
        ("a.exe", 5),
        ("b.exe", 9),
        ("c.exe", 6),
        ("d.exe", 7),
    ]:
        records += app_events(count, name)
    result = evaluate(ok(records))
    titles = [f.title for f in result.findings]
    assert len(titles) == crashes.MAX_APP_FINDINGS == 3
    assert [t.split()[2] for t in titles] == ["b.exe", "d.exe", "c.exe"]


def test_blue_screen_sorts_above_an_application_warning():
    records = app_events(5) + [blue_screen(day=2)]
    result = evaluate(ok(records))
    assert result.findings[0].severity is Severity.BAD
    assert result.findings[1].severity is Severity.WARN


@pytest.mark.parametrize(
    "bad_record",
    [
        {},
        {"id": 1001},
        {"id": 1001, "time": "not a date", "log": "System"},
        {"id": "1001", "time": "2026-11-10T10:00:00+00:00"},
        {"id": None, "time": None},
        {"id": 1000, "time": "2026-11-10T10:00:00+00:00", "message": None},
        {"id": 1000, "time": "2026-11-10T10:00:00+00:00", "message": 42},
        {"id": 1002, "time": "2026-11-10T10:00:00+00:00", "message": ""},
        {"id": 1000, "time": "2026-11-10T10:00:00+00:00", "app": None},
        {"id": 1000, "time": "2026-11-10T10:00:00+00:00", "app": 42},
        {"id": 1002, "time": "2026-11-10T10:00:00+00:00", "app": "  "},
        {"id": 41, "time": 12345},
        {"id": True, "time": "2026-11-10T10:00:00+00:00"},
        {"id": 41.5, "time": "2026-11-10T10:00:00+00:00"},
        "not a record",
        None,
    ],
)
def test_odd_records_are_skipped_without_raising(bad_record):
    result = evaluate(ok([bad_record]))
    assert result.status is Status.OK


def test_odd_records_do_not_hide_good_ones():
    records = [{}, None, blue_screen(day=4), {"id": "x"}]
    result = evaluate(ok(records))
    assert result.status is Status.BAD


def test_texts_are_plain_english():
    records = (
        [blue_screen()] + shutdowns(3) + app_events(5) + app_events(5, "b")
    )
    result = evaluate(ok(records))
    for text in all_texts(result):
        for banned in ("1001", "41", "6008", "Event", "Kernel", "0x"):
            assert banned not in text, (banned, text)


# --- kinds of program ----------------------------------------------------

STEP_BANS = (
    "install the latest",
    "reinstall",
    "maker's website, over",
    "open ",
)


def test_a_windows_component_gets_its_own_plain_finding():
    records = app_events(5, "svchost.exe")
    (item,) = evaluate(ok(records)).findings
    assert item.title == "The Windows component svchost.exe keeps crashing"
    assert item.found.startswith("svchost.exe crashed 5 times")
    assert "part of Windows" in item.means
    steps = " ".join(item.do).lower()
    assert "windows update" in steps and "restart" in steps
    assert "services" in steps
    for ban in STEP_BANS:
        assert ban not in steps


def test_tools_are_combined_into_one_warning_with_counts():
    records = app_events(6, "python.exe") + app_events(5, "ffmpeg.exe")
    result = evaluate(ok(records))
    (item,) = result.findings
    assert item.severity is Severity.WARN
    assert item.title == "Tools run by other programs keep failing"
    assert "python.exe, 6 times; ffmpeg.exe, 5 times" in item.found
    assert "script or job" in item.means
    steps = " ".join(item.do).lower()
    assert "what was running" in steps and "update the tool" in steps
    for ban in STEP_BANS:
        assert ban not in steps


def test_a_tool_below_the_threshold_is_not_listed():
    records = app_events(6, "python.exe") + app_events(2, "ffmpeg.exe")
    (item,) = evaluate(ok(records)).findings
    assert "ffmpeg" not in item.found


def test_tools_do_not_use_up_the_application_slots():
    records = app_events(9, "python.exe") + app_events(8, "ffmpeg.exe")
    for name in ("a.exe", "b.exe", "c.exe"):
        records += app_events(5, name)
    result = evaluate(ok(records))
    assert len(result.findings) == crashes.MAX_APP_FINDINGS + 1


def test_the_three_kinds_together():
    records = (
        app_events(5, "svchost.exe")
        + app_events(5, "python.exe")
        + app_events(5, "ffmpeg.exe")
        + app_events(5, "example.exe")
    )
    titles = [f.title for f in evaluate(ok(records)).findings]
    assert len(titles) == 3
    assert any(t.startswith("The Windows component") for t in titles)
    assert any(t.startswith("Tools run by other") for t in titles)
    assert any(t == "The program example.exe keeps crashing" for t in titles)


def test_components_and_applications_share_the_three_slots():
    records = []
    for name, count in [
        ("svchost.exe", 9),
        ("explorer.exe", 8),
        ("dwm.exe", 7),
        ("example.exe", 6),
    ]:
        records += app_events(count, name)
    findings = evaluate(ok(records)).findings
    assert len(findings) == crashes.MAX_APP_FINDINGS
    assert not any("example.exe" in f.title for f in findings)


def test_an_ordinary_application_keeps_its_advice():
    (item,) = evaluate(ok(app_events(5, "example.exe"))).findings
    assert "open the program again" in " ".join(item.do)
    assert "Install the latest version of the program" in " ".join(item.do)
    assert item.title == "The program example.exe keeps crashing"


def test_review_11_a_crash_in_another_display_language_is_found():
    spanish = "Nombre de la aplicación con errores: editor.exe"
    records = [
        {**app_crash("editor.exe", day=day), "message": spanish}
        for day in range(1, 6)
    ]
    result = evaluate(ok(records))
    assert result.status is Status.WARN
    assert result.findings[0].title == "The program editor.exe keeps crashing"


def test_the_name_comes_from_the_property_not_the_message():
    english = "Faulting application name: other.exe, version: 1.0"
    records = [
        {**app_crash("editor.exe", day=day), "message": english}
        for day in range(1, 6)
    ]
    (item,) = evaluate(ok(records)).findings
    assert "editor.exe" in item.title and "other.exe" not in item.title


# --- the source must match as well as the number (finding 8) --------


def test_review_8_event_41_from_another_source_is_not_a_shutdown():
    record = {
        **crash_event(41, day=5),
        "provider": "Microsoft-Windows-Hyper-V-Hypervisor",
    }
    result = evaluate(ok([record]))
    assert result.status is Status.OK
    assert result.findings == ()


@pytest.mark.parametrize("event_id", [41, 6008])
def test_a_shutdown_event_from_its_own_source_still_counts(event_id):
    result = evaluate(ok([crash_event(event_id, day=5)]))
    assert result.findings[0].title == "The PC shut down without warning"


@pytest.mark.parametrize(
    "event_id,provider",
    [(41, "EventLog"), (6008, "Microsoft-Windows-Kernel-Power"), (41, None)],
)
def test_a_shutdown_number_from_the_wrong_source_is_ignored(
    event_id, provider
):
    record = {**crash_event(event_id, day=5), "provider": provider}
    assert evaluate(ok([record])).findings == ()


def test_a_shutdown_event_outside_the_system_log_is_ignored():
    record = crash_event(41, day=5, log="Application")
    assert evaluate(ok([record])).findings == ()


def test_app_events_from_another_source_are_not_crashes():
    records = [
        {**app_crash("editor.exe", day=day), "provider": "Some Updater"}
        for day in range(1, 8)
    ] + [
        {**app_hang("editor.exe", day=day), "provider": "Some Updater"}
        for day in range(1, 8)
    ]
    assert evaluate(ok(records)).findings == ()


def test_provider_names_match_in_any_letter_case():
    records = [
        {**app_crash("editor.exe", day=day), "provider": "APPLICATION ERROR"}
        for day in range(1, 6)
    ]
    assert evaluate(ok(records)).findings


def test_review_11_three_restarts_minutes_apart_are_three_shutdowns():
    loop = [crash_event(41, day=5, hour=9, minute=m) for m in (0, 8, 16)]
    result = evaluate(ok(loop))
    assert result.status is Status.BAD
    (item,) = result.findings
    assert "3 times" in item.found


def test_two_blue_screens_from_one_source_minutes_apart_count_twice():
    records = [blue_screen(day=12, hour=8, minute=m) for m in (0, 5)]
    (item,) = evaluate(ok(records)).findings
    assert "2 blue screens" in item.found


def test_review_11_one_application_crash_is_not_denied():
    result = evaluate(ok([app_crash("chrome.exe", day=12)]))
    assert result.status is Status.OK
    assert result.ok_line == (
        "At least one crash or freeze was recorded in the last 30 days, "
        "below the warning level."
    )


def test_two_crashes_of_one_program_on_different_days_are_not_called_none():
    records = [
        app_crash("chrome.exe", day=3),
        app_crash("chrome.exe", day=9),
    ]
    result = evaluate(ok(records))
    assert result.status is Status.OK
    assert result.ok_line == (
        "At least one crash or freeze was recorded in the last 30 days, "
        "below the warning level."
    )


def test_crashes_below_the_threshold_are_not_denied():
    result = evaluate(ok(app_events(crashes.APP_REPEAT_AT - 1)))
    assert result.ok_line == crashes.BELOW_WARNING_LINE


def test_one_freeze_alone_gets_the_no_count_line():
    result = evaluate(ok([app_hang("invented.exe", day=12)]))
    assert result.status is Status.OK
    assert result.ok_line == (
        "At least one crash or freeze was recorded in the last 30 days, "
        "below the warning level."
    )


def test_one_freeze_is_not_denied():
    result = evaluate(ok([app_hang("example.exe", day=12)]))
    assert result.ok_line == crashes.BELOW_WARNING_LINE


def test_records_that_are_not_crashes_keep_the_no_crashes_line():
    stray = {**blue_screen(day=12), "provider": "Example Provider"}
    result = evaluate(ok([stray]))
    assert result.ok_line == "No crashes in the last 30 days."


@pytest.mark.parametrize("named", [True, False])
def test_the_shutdown_date_is_the_date_it_was_recorded(named):
    # Windows writes the record at the next start, so the day can be late.
    result = crashes.evaluate(ok([crash_event(41, day=12)])).shown(
        hidden=not named
    )
    (item,) = result.findings
    assert item.found == (
        "Windows shut down unexpectedly once in the last 30 days, "
        "most recently recorded on Nov 12, 2026."
    )


def test_a_blue_screen_date_is_still_the_day_it_happened():
    (item,) = evaluate(ok([blue_screen(day=12)])).findings
    assert "most recently on Nov 12, 2026" in item.found


def _crash_class_records(
    crash_count, freeze_count, screen_count, nameless, spread
):
    """Records of each kind; one day, or one per day from day 1.

    A nameless record is a crash whose path is empty.
    """
    day = (lambda n: 1 + n) if spread else (lambda n: 12)
    return (
        [app_crash("example.exe", day=day(n)) for n in range(crash_count)]
        + [app_hang("other.exe", day=day(n)) for n in range(freeze_count)]
        + [blue_screen(day=day(n)) for n in range(screen_count)]
        + [app_crash("", day=day(n)) for n in range(nameless)]
    )


@pytest.mark.parametrize("spread", [False, True], ids=["one-day", "spread"])
@pytest.mark.parametrize("nameless", [0, 1])
@pytest.mark.parametrize("screens", [0, 1, 2])
@pytest.mark.parametrize(
    "freezes", [0, 1, crashes.APP_REPEAT_AT - 1, crashes.APP_REPEAT_AT]
)
@pytest.mark.parametrize(
    "crash_count", [0, 1, crashes.APP_REPEAT_AT - 1, crashes.APP_REPEAT_AT]
)
def test_the_all_clear_line_says_none_only_when_nothing_was_recorded(
    crash_count, freezes, screens, nameless, spread
):
    """Class check for R11-7, R12-1 and R13-1: the sentence is true."""
    records = _crash_class_records(
        crash_count, freezes, screens, nameless, spread
    )
    result = evaluate(ok(records))
    if result.findings:
        return
    line = result.ok_line.lower()
    if records:
        # Not "none", not a count, and true for a freeze as for a crash.
        assert "recorded" in line and "crash or freeze" in line
        assert not any(word in line for word in ("no ", "none", "few"))
        assert not any(char.isdigit() for char in line.replace("30 days", ""))
    else:
        assert line.startswith("no crashes")
