"""Services rules: the same service failing again and again."""

import pytest
from builders import all_texts, ok, service_failure, stamp

from streammedic.model import Severity, Status
from streammedic.powershell import could_not_check
from streammedic.rules import services


def evaluate(collected):
    """The rule's result as a view shows it with hiding off."""
    return services.evaluate(collected).shown(hidden=False)


def failures(count, name="Example Service"):
    return [
        service_failure(name, day=1 + i % 28, hour=i % 20)
        for i in range(count)
    ]


def test_empty_records_is_ok_with_the_all_good_line():
    result = evaluate(ok([]))
    assert result.status is Status.OK
    assert result.ok_line == "No services kept stopping in the last 30 days."


def test_could_not_check_carries_the_reason():
    result = evaluate(could_not_check("PowerShell timed out"))
    assert result.status is Status.COULD_NOT_CHECK
    assert result.reason == "PowerShell timed out"
    assert result.findings == ()


def test_thresholds_are_three_and_eight():
    assert services.WARN_AT == 3
    assert services.BAD_AT == 8


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (0, Status.OK),
        (services.WARN_AT - 1, Status.OK),
        (services.WARN_AT, Status.WARN),
        (services.WARN_AT + 1, Status.WARN),
        (services.BAD_AT - 1, Status.WARN),
        (services.BAD_AT, Status.BAD),
        (services.BAD_AT + 1, Status.BAD),
    ],
)
def test_failure_count_thresholds(count, expected):
    assert evaluate(ok(failures(count))).status is expected


def test_one_finding_per_service_worst_first():
    records = failures(3, "Alpha Service") + failures(9, "Beta Service")
    result = evaluate(ok(records))
    assert [f.severity for f in result.findings] == [
        Severity.BAD,
        Severity.WARN,
    ]
    assert "Beta Service" in result.findings[0].title
    assert "Alpha Service" in result.findings[1].title


def test_failures_of_different_services_are_not_added_together():
    records = failures(2, "Alpha Service") + failures(2, "Beta Service")
    assert evaluate(ok(records)).status is Status.OK


def test_service_names_match_regardless_of_case_and_spacing():
    records = (
        failures(2, "Alpha Service")
        + failures(1, "alpha service")
        + failures(1, "  Alpha Service ")
    )
    result = evaluate(ok(records))
    assert len(result.findings) == 1
    assert "4 times" in result.findings[0].found


def test_found_names_the_count_and_the_latest_date():
    records = [
        service_failure("Beta Service", day=3),
        service_failure("Beta Service", day=17),
        service_failure("Beta Service", day=9),
    ]
    (item,) = evaluate(ok(records)).findings
    assert "3 times" in item.found
    assert "Nov 17, 2026" in item.found


def test_every_failure_kind_counts():
    records = [
        service_failure("Beta Service", event_id=i, day=2)
        for i in (7000, 7009, 7023, 7024, 7031, 7034)
    ]
    assert evaluate(ok(records)).status is Status.WARN


def test_audio_services_get_audio_advice():
    (item,) = evaluate(ok(failures(8, "Example Audio"))).findings
    advice = " ".join(item.do).lower()
    assert "audio" in advice and "driver" in advice


T = "2026-11-10T10:00:00+00:00"


@pytest.mark.parametrize(
    "bad_record",
    [
        {},
        {"id": 7031, "props": ["Beta Service"]},
        {"id": 7031, "props": ["Beta Service"], "time": "garbage"},
        {"id": 7031, "props": [""], "time": T},
        {"id": 7031, "props": [None], "time": T},
        {"id": 7031, "props": [77], "time": T},
        {"id": 7031, "props": [["x"]], "time": T},
        {"id": 7031, "props": "Beta Service", "time": T},
        {"id": 7031, "props": [], "time": T},
        {"id": 7031, "time": T},
        {"props": ["Beta Service"], "time": T},
        {"id": "7031", "props": ["Beta Service"], "time": T},
        {"id": 7031, "props": ["Beta Service"], "time": 5},
        "not a record",
        None,
    ],
)
def test_odd_records_are_skipped_without_raising(bad_record):
    result = evaluate(ok([bad_record] * 10))
    assert result.status is Status.OK


def test_odd_records_do_not_hide_good_ones():
    records = [None, {}] + failures(3) + [{"props": [4]}]
    assert evaluate(ok(records)).status is Status.WARN


def test_texts_are_plain_english():
    result = evaluate(ok(failures(8, "Example Audio")))
    for text in all_texts(result):
        for banned in ("7031", "7034", "Event", "0x", "Service Control"):
            assert banned not in text, (banned, text)


# --- which property holds the service name -----------------------------

EVENT_IDS = (7000, 7009, 7023, 7024, 7031, 7034)


def test_the_name_position_table_covers_every_requested_event():
    assert set(services.NAME_POSITION) == set(EVENT_IDS)
    assert services.NAME_POSITION[7009] == 1
    assert all(services.NAME_POSITION[i] == 0 for i in EVENT_IDS if i != 7009)


@pytest.mark.parametrize("event_id", EVENT_IDS)
def test_the_service_name_comes_from_the_right_property(event_id):
    record = service_failure("Example Service", event_id=event_id)
    assert services.service_name(record) == "Example Service"
    records = [
        service_failure("Example Service", day=d, event_id=event_id)
        for d in (1, 2, 3)
    ]
    (item,) = evaluate(ok(records)).findings
    # The title says what Windows recorded (ticket 50).
    words = {
        services.Kind.CRASHED: "keeps crashing",
        services.Kind.DID_NOT_START: "keeps failing to start",
        services.Kind.REPORTED_ERROR: "keeps reporting an error and stopping",
    }[services.record_kind(event_id)]
    assert item.title == f"Example Service {words}"


def test_a_timeout_in_the_first_property_is_not_the_name():
    record = {
        "time": T,
        "id": 7009,
        "props": ["30000", "Example Service"],
    }
    assert services.service_name(record) == "Example Service"
    records = [service_failure("Example Service", event_id=7009)] * 3
    (item,) = evaluate(ok(records)).findings
    assert "30000" not in item.title + item.found


@pytest.mark.parametrize(
    "props",
    [
        ["30000"],
        ["30000", ""],
        ["30000", "45000"],
        ["30000", None],
        ["30000", " 60000 "],
    ],
)
def test_a_missing_or_numeric_name_is_never_a_service(props):
    records = [{"time": T, "id": 7009, "props": props}] * 10
    assert evaluate(ok(records)).status is Status.OK


@pytest.mark.parametrize("name", ["", "   ", "30000", " 1053 "])
def test_an_empty_or_digits_only_name_is_dropped(name):
    records = [
        {"time": T, "id": 7031, "props": [name, "2"]} for _ in range(10)
    ]
    assert evaluate(ok(records)).status is Status.OK
    assert services.service_name(records[0]) is None


def test_names_with_digits_in_them_are_kept():
    records = failures(3, "Example Service 2")
    (item,) = evaluate(ok(records)).findings
    assert "Example Service 2" in item.title


def test_an_event_number_not_in_the_table_is_ignored():
    records = [{"time": T, "id": 7001, "props": ["Beta Service"]}] * 10
    assert evaluate(ok(records)).status is Status.OK


# --- warnings are merged -------------------------------------------------


def five_warning_services():
    records = []
    for i, name in enumerate(["Alpha", "Beta", "Gamma", "Delta", "Omega"]):
        records += failures(3 + i % 3, f"{name} Service")
    return records


def test_one_bad_service_and_five_warning_services_make_two_findings():
    records = failures(9, "Windows Audio") + five_warning_services()
    result = evaluate(ok(records))
    assert len(result.findings) == 2
    bad, merged = result.findings
    assert bad.severity is Severity.BAD
    assert "Windows Audio" in bad.title
    assert merged.severity is Severity.WARN
    assert merged.title == "5 other services had trouble a few times"
    for name in ("Alpha", "Beta", "Gamma", "Delta", "Omega"):
        assert f"{name} Service crashed " in merged.found


def test_the_merged_finding_gives_each_name_its_count():
    records = failures(3, "Alpha Service") + failures(5, "Beta Service")
    result = evaluate(ok(records))
    (merged,) = result.findings
    assert merged.title == "2 services had trouble a few times"
    assert (
        "Beta Service crashed 5 times; Alpha Service crashed 3 times"
        in merged.found
    )
    assert merged.found.index("Beta") < merged.found.index("Alpha")


def test_the_merged_finding_has_one_meaning_and_one_set_of_steps():
    result = evaluate(ok(five_warning_services()))
    (merged,) = result.findings
    assert merged.means
    assert 1 <= len(merged.do) <= 6


def test_bad_services_stay_one_each():
    records = failures(8, "Alpha Service") + failures(9, "Beta Service")
    result = evaluate(ok(records))
    assert len(result.findings) == 2
    assert all(f.severity is Severity.BAD for f in result.findings)


def test_one_warning_service_alone_is_not_merged():
    (item,) = evaluate(ok(failures(4, "Alpha Service"))).findings
    assert item.title == "Alpha Service keeps crashing"


def test_a_long_list_of_names_is_cut_short():
    records = []
    for i in range(services.MAX_LISTED + 4):
        records += failures(3, f"Service Number {chr(65 + i)}")
    (merged,) = evaluate(ok(records)).findings
    assert (
        merged.title
        == f"{services.MAX_LISTED + 4} services had trouble a few times"
    )
    assert "; and 4 more" in merged.found
    assert merged.found.count(" crashed 3 times") == services.MAX_LISTED


def test_the_merged_finding_keeps_audio_advice_when_a_name_needs_it():
    records = failures(3, "Alpha Service") + failures(3, "Example Audio")
    (merged,) = evaluate(ok(records)).findings
    assert "sound driver" in " ".join(merged.do)


def test_the_merged_finding_is_dated_by_its_newest_failure():
    records = [service_failure("Alpha Service", day=d) for d in (1, 2, 3)] + [
        service_failure("Beta Service", day=d) for d in (5, 6, 20)
    ]
    (merged,) = evaluate(ok(records)).findings
    assert "Nov 20, 2026" in merged.found


def test_the_merged_finding_speaks_of_services_in_the_plural():
    (merged,) = evaluate(ok(five_warning_services())).findings
    steps = " ".join(merged.do)
    assert "gives the services a clean start" in steps
    assert "gives the service a clean" not in steps
    assert "If any of these services belong" in steps


def test_one_service_keeps_singular_steps():
    (item,) = evaluate(ok(failures(4))).findings
    assert "gives the service a clean start" in " ".join(item.do)


def at(record, day, hour, minute):
    """``record`` moved to the given moment."""
    return {**record, "time": stamp(day, hour, minute)}


def timed_out_start(name, day, minute_7000=0):
    """One failed start: 7009 for the timeout, then 7000 for the failure."""
    return [
        at(service_failure(name, event_id=7009), day, 9, 0),
        at(service_failure(name, event_id=7000), day, 9, minute_7000),
    ]


def test_review_11_a_timeout_and_its_failed_start_count_once():
    records = timed_out_start("Windows Audio", 3)
    records += timed_out_start("Windows Audio", 4)
    result = evaluate(ok(records))
    assert result.status is Status.OK


def test_one_timed_out_start_per_day_is_counted_per_day():
    records = [r for d in (3, 4, 5) for r in timed_out_start("Example", d)]
    (item,) = evaluate(ok(records)).findings
    assert "3 times" in item.found


def test_the_pair_window_is_sixty_seconds():
    assert services.START_PAIR_SECONDS == 60


def test_a_timeout_and_a_failed_start_a_minute_apart_count_once():
    records = [r for d in (3, 4, 5) for r in timed_out_start("Example", d, 1)]
    (item,) = evaluate(ok(records)).findings
    assert "3 times" in item.found


def test_a_timeout_and_a_failed_start_further_apart_count_twice():
    records = timed_out_start("Example", 3, minute_7000=2)
    records += timed_out_start("Example", 4, minute_7000=2)
    (item,) = evaluate(ok(records)).findings
    assert "4 times" in item.found


def test_two_failed_starts_a_minute_apart_without_a_timeout_count_twice():
    one = service_failure("Example", event_id=7000)
    records = [at(one, 3, 9, 0), at(one, 3, 9, 1), at(one, 4, 9, 0)]
    (item,) = evaluate(ok(records)).findings
    assert "3 times" in item.found


def test_a_timeout_pairs_with_one_failed_start_only():
    timeout = service_failure("Example", event_id=7009)
    start = service_failure("Example", event_id=7000)
    records = [at(timeout, 3, 9, 0), at(start, 3, 9, 0), at(start, 3, 9, 1)]
    records.append(at(start, 4, 9, 0))
    (item,) = evaluate(ok(records)).findings
    assert "3 times" in item.found
