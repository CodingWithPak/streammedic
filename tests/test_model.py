"""The report model: shapes, ordering, and the overall light."""

import itertools
from datetime import datetime, timezone

import pytest

from streammedic.model import (
    CheckResult,
    Finding,
    Light,
    Report,
    Severity,
    Status,
)


def finding(severity, title="Example", day=None):
    when = datetime(2026, 11, day, tzinfo=timezone.utc) if day else None
    return Finding(
        severity=severity,
        title=title,
        found="Found it.",
        means="It means this.",
        do=("Step one.",),
        latest=when,
    )


def test_no_findings_is_ok_and_carries_the_all_good_line():
    result = CheckResult.from_findings("Crashes", [], "No crashes.")
    assert result.status is Status.OK
    assert result.findings == ()
    assert result.ok_line == "No crashes."


def test_status_is_the_worst_finding():
    result = CheckResult.from_findings(
        "Crashes",
        [finding(Severity.WARN), finding(Severity.BAD)],
        "No crashes.",
    )
    assert result.status is Status.BAD
    assert result.ok_line == ""


def test_warn_only_is_warn():
    result = CheckResult.from_findings(
        "Crashes", [finding(Severity.WARN)], "No crashes."
    )
    assert result.status is Status.WARN


def test_could_not_check_carries_reason_and_no_findings():
    result = CheckResult.could_not_check("Crashes", "Access was denied")
    assert result.status is Status.COULD_NOT_CHECK
    assert result.reason == "Access was denied"
    assert result.findings == ()


def test_findings_are_worst_first_then_most_recent_first():
    result = CheckResult.from_findings(
        "Crashes",
        [
            finding(Severity.WARN, "warn-new", 20),
            finding(Severity.BAD, "bad-old", 2),
            finding(Severity.WARN, "warn-old", 3),
            finding(Severity.BAD, "bad-new", 9),
            finding(Severity.WARN, "warn-undated"),
        ],
        "No crashes.",
    )
    assert [f.title for f in result.findings] == [
        "bad-new",
        "bad-old",
        "warn-new",
        "warn-old",
        "warn-undated",
    ]


def result_with(status):
    if status is Status.COULD_NOT_CHECK:
        return CheckResult.could_not_check("Check", "No access")
    if status is Status.OK:
        return CheckResult.from_findings("Check", [], "All good.")
    severity = Severity.WARN if status is Status.WARN else Severity.BAD
    return CheckResult.from_findings("Check", [finding(severity)], "x")


def expected_light(statuses):
    if Status.BAD in statuses:
        return Light.RED
    if Status.WARN in statuses:
        return Light.YELLOW
    return Light.GREEN


@pytest.mark.parametrize(
    "statuses", list(itertools.product(list(Status), repeat=4))
)
def test_light_and_count_for_every_combination(statuses):
    report = Report(tuple(result_with(s) for s in statuses))
    assert report.light is expected_light(statuses)
    ran = sum(1 for s in statuses if s is not Status.COULD_NOT_CHECK)
    assert report.checks_ran == ran
    assert report.checks_total == 4


def test_could_not_check_does_not_change_the_light():
    report = Report(
        (
            result_with(Status.OK),
            result_with(Status.OK),
            result_with(Status.OK),
            result_with(Status.COULD_NOT_CHECK),
        )
    )
    assert report.light is Light.GREEN
    assert report.checks_ran == 3


def test_report_findings_run_worst_first_across_checks():
    warn = CheckResult.from_findings(
        "A", [finding(Severity.WARN, "warn", 25)], "x"
    )
    bad = CheckResult.from_findings(
        "B", [finding(Severity.BAD, "bad", 1)], "x"
    )
    report = Report((warn, bad))
    assert [f.title for f in report.findings] == ["bad", "warn"]


def test_the_unread_space_note_takes_one_checked_drive_letter():
    from streammedic.model import Note, NotSafeError, ToolNote

    assert ToolNote(Note.SPACE_UNREAD, drive="D") == (
        "The free space of drive D: could not be read."
    )
    assert ToolNote(Note.SPACE_UNREAD) == (
        "The free space of a drive could not be read."
    )
    for bad in ("d", "CD", "Ｃ", "", "1", 3):
        with pytest.raises(NotSafeError):
            ToolNote(Note.SPACE_UNREAD, drive=bad)
    with pytest.raises(NotSafeError):
        ToolNote(Note.SPACE_UNREAD, 1)
    with pytest.raises(NotSafeError):
        ToolNote(Note.NO_DISKS, drive="C")
