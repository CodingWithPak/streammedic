"""Disk and memory rules: disk health, free space, memory, low memory."""

import pytest
from builders import all_texts, disk, low_memory, memory, ok, volume

from streammedic.model import Severity, Status
from streammedic.powershell import could_not_check
from streammedic.rules import disk_memory


def evaluate(collected):
    """The rule's result as a view shows it with hiding off."""
    return disk_memory.evaluate(collected).shown(hidden=False)


def test_everything_read_and_fine_is_the_all_good_line():
    records = [disk(), volume("C", 1000, 500), memory(1000, 500)]
    result = evaluate(ok(records))
    assert result.status is Status.OK
    assert result.ok_line == (
        "Disks are healthy, drives have room and memory is fine."
    )
    assert result.notes == ()


def test_empty_records_claim_nothing_and_say_what_was_not_read():
    result = evaluate(ok([]))
    assert result.status is Status.OK
    assert "healthy" not in result.ok_line
    assert "room" not in result.ok_line and "fine" not in result.ok_line
    assert len(result.notes) == 3


def test_could_not_check_carries_the_reason():
    result = evaluate(could_not_check("Access was denied"))
    assert result.status is Status.COULD_NOT_CHECK
    assert result.reason == "Access was denied"
    assert result.findings == ()


def test_healthy_everything_is_ok():
    records = [
        disk(),
        volume("C", 1000, 500),
        memory(1000, 500),
    ]
    assert evaluate(ok(records)).status is Status.OK


@pytest.mark.parametrize("health", ["Warning", "Unhealthy", "Degraded"])
def test_a_disk_that_is_not_healthy_is_bad(health):
    result = evaluate(ok([disk("Example Disk", health)]))
    assert result.status is Status.BAD
    (item,) = result.findings
    assert item.severity is Severity.BAD
    assert "Example Disk" in item.title


def test_healthy_in_any_letter_case_is_fine():
    assert evaluate(ok([disk(health="healthy")])).status is (Status.OK)


def test_a_failing_disk_says_back_up_first_and_repair_or_replace():
    (item,) = evaluate(ok([disk(health="Unhealthy")])).findings
    steps = [s.lower() for s in item.do]
    assert "back up" in steps[0]
    assert any("repair shop" in s or "replace" in s for s in steps)


def test_unknown_health_is_not_a_failure():
    assert evaluate(ok([disk(health="Unknown")])).status is (Status.OK)


@pytest.mark.parametrize("health", ["Unknown", "", None])
def test_c7_unknown_disk_health_is_not_called_healthy(health):
    records = [disk(health=health), volume("C", 1000, 500), memory(1000, 500)]
    result = evaluate(ok(records))
    assert "Disks are healthy" not in result.ok_line
    assert result.ok_line == "Drives have room and memory is fine."
    assert result.notes == ("The health of one disk could not be read.",)


def test_one_unknown_disk_among_healthy_ones_is_still_said():
    records = [disk(), disk(health="Unknown"), disk(health="Unknown")]
    records += [volume("C", 1000, 500), memory(1000, 500)]
    result = evaluate(ok(records))
    assert "Disks are healthy" not in result.ok_line
    assert result.notes == ("The health of two disks could not be read.",)


def test_a_failing_disk_with_no_name_is_still_reported():
    result = evaluate(ok([disk(name=None, health="Unhealthy")]))
    assert result.status is Status.BAD
    (item,) = result.findings
    assert item.title == "A disk is not healthy"


def test_thresholds():
    assert disk_memory.FREE_WARN_PERCENT == 10
    assert disk_memory.FREE_BAD_PERCENT == 5
    assert disk_memory.MEMORY_WARN_PERCENT == 90
    assert disk_memory.LOW_MEMORY_WARN_AT == 1


@pytest.mark.parametrize(
    ("free", "expected"),
    [
        (101, Status.OK),
        (100, Status.OK),
        (99, Status.WARN),
        (51, Status.WARN),
        (50, Status.WARN),
        (49, Status.BAD),
        (0, Status.BAD),
    ],
)
def test_free_space_boundaries_on_a_thousand_byte_drive(free, expected):
    result = evaluate(ok([volume("D", 1000, free)]))
    assert result.status is expected
    if expected is not Status.OK:
        assert "D:" in result.findings[0].title


def test_free_space_found_text_has_percent_and_sizes():
    gib = 1024**3
    record = volume("C", 500 * gib, 25 * gib)
    (item,) = evaluate(ok([record])).findings
    assert "5.0%" in item.found
    assert "25 GB" in item.found and "500 GB" in item.found


def test_each_full_drive_gets_its_own_finding():
    records = [volume("C", 1000, 90), volume("D", 1000, 10)]
    result = evaluate(ok(records))
    assert len(result.findings) == 2
    assert result.findings[0].severity is Severity.BAD
    assert "D:" in result.findings[0].title


@pytest.mark.parametrize(
    ("free_kb", "expected"),
    [
        (101, Status.OK),
        (100, Status.OK),
        (99, Status.WARN),
        (0, Status.WARN),
    ],
)
def test_memory_in_use_boundaries(free_kb, expected):
    result = evaluate(ok([memory(1000, free_kb)]))
    assert result.status is expected
    if expected is Status.WARN:
        assert result.findings[0].severity is Severity.WARN
        assert "memory" in result.findings[0].found.lower()


def test_any_low_memory_event_is_a_warning_with_count_and_date():
    result = evaluate(ok([low_memory(day=4), low_memory(day=19)]))
    assert result.status is Status.WARN
    (item,) = result.findings
    assert "2 times" in item.found
    assert "Nov 19, 2026" in item.found


def test_one_low_memory_event_is_enough():
    assert evaluate(ok([low_memory()])).status is Status.WARN


def test_worst_finding_decides_the_status():
    records = [low_memory(), volume("C", 1000, 10)]
    result = evaluate(ok(records))
    assert result.status is Status.BAD
    assert len(result.findings) == 2


@pytest.mark.parametrize(
    "bad_record",
    [
        {},
        {"kind": "disk"},
        {"kind": "disk", "name": "Example Disk"},
        {"kind": "disk", "name": "Example Disk", "health": None},
        {"kind": "disk", "name": "Example Disk", "health": 3},
        {"kind": "volume"},
        {"kind": "volume", "letter": "C", "size": 0, "free": 0},
        {"kind": "volume", "letter": "C", "size": "big", "free": 1},
        {"kind": "volume", "letter": "C", "size": 1000, "free": None},
        {"kind": "volume", "letter": "C", "size": 1000, "free": -5},
        {"kind": "volume", "letter": "C", "size": 1000, "free": 5000},
        {"kind": "volume", "letter": "C", "size": True, "free": True},
        {"kind": "volume", "letter": "C", "size": 1000.5, "free": 1},
        {"kind": "memory"},
        {"kind": "memory", "total_kb": 0, "free_kb": 0},
        {"kind": "memory", "total_kb": "x", "free_kb": 1},
        {"kind": "memory", "total_kb": 1000, "free_kb": None},
        {"kind": "memory", "total_kb": 1000, "free_kb": -1},
        {"kind": "memory", "total_kb": 1000, "free_kb": 2000},
        {"kind": "lowmemory"},
        {"kind": "lowmemory", "time": "garbage"},
        {"kind": "lowmemory", "time": None},
        {"kind": "mystery", "size": 1},
        {"kind": None},
        "not a record",
        None,
    ],
)
def test_odd_records_are_skipped_without_raising(bad_record):
    result = evaluate(ok([bad_record]))
    assert result.status is Status.OK


def test_odd_records_do_not_hide_good_ones():
    records = [None, {}, {"kind": "volume"}, volume("C", 1000, 10)]
    assert evaluate(ok(records)).status is Status.BAD


def test_texts_are_plain_english():
    records = [
        disk(health="Unhealthy"),
        volume("C", 1000, 10),
        volume("D", 1000, 80),
        memory(1000, 10),
        low_memory(),
    ]
    for text in all_texts(evaluate(ok(records))):
        assert "Event" not in text and "2004" not in text


def test_review_11_a_fixed_drive_with_no_size_is_named_not_cleared():
    records = [
        disk(),
        volume("C", 1000, 500),
        volume("D", 0, 0),
        memory(1000, 500),
    ]
    result = evaluate(ok(records))
    assert result.status is Status.OK
    assert "room" not in result.ok_line
    assert result.ok_line == "Disks are healthy and memory is fine."
    assert "The free space of drive D: could not be read." in result.notes


def test_an_unread_drive_with_no_valid_letter_is_a_drive():
    records = [volume("C", 1000, 500), volume("%%", 0, 0)]
    result = evaluate(ok(records))
    assert "The free space of a drive could not be read." in result.notes


def test_each_unread_drive_has_its_own_note():
    records = [volume("C", 1000, 500), volume("D", 0, 0), volume("E")]
    records[-1] = {"kind": "volume", "letter": "E", "size": None}
    notes = evaluate(ok(records)).notes
    assert "The free space of drive D: could not be read." in notes
    assert "The free space of drive E: could not be read." in notes


def test_readable_drives_still_say_drives_have_room():
    records = [disk(), volume("C", 1000, 500), memory(1000, 500)]
    result = evaluate(ok(records))
    assert result.ok_line == (
        "Disks are healthy, drives have room and memory is fine."
    )
    assert result.notes == ()
