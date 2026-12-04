"""Ticket 28: only recent results by default, the whole PC in the light.

A scan keeps the time it was taken; a report built from it shows the
findings of the last ``RECENT_DAYS`` days plus anything true now, and
says how many older ones are hidden and how serious they are.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone

import windowhelpers as h

from streammedic import scan, textview, verdict
from streammedic.lookback import RECENT_DAYS
from streammedic.model import Light, Severity

TAKEN = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def aged(title, severity=Severity.WARN, days=None, moment=None):
    """An invented finding whose latest event is ``days`` before TAKEN."""
    if moment is None and days is not None:
        moment = TAKEN - timedelta(days=days)
    return dataclasses.replace(h.finding(title, severity), latest=moment)


def timed(results, taken=TAKEN):
    """A finished scan of these results, taken at ``taken``."""
    return dataclasses.replace(h.scan_of(results), taken=taken)


def shown(finished, hidden=True, show_all=False):
    return scan.report_of(finished, hidden, show_all=show_all).shown()


def titles(report):
    return [item.title for item in report.findings]


def printed(finished, show_all=False):
    report = scan.report_of(finished, True, show_all=show_all)
    written = []
    assert textview.print_report(report, written.append) == 0
    return written[0]


# --- the drop rule ------------------------------------------------------


def test_a_recent_and_a_timeless_finding_are_shown_an_old_one_is_not():
    finished = timed(
        [
            h.result(
                h.NAMES[0],
                aged("Three days old", days=3),
                aged("Ten days old", days=10),
                aged("True now"),
            )
        ]
    )
    report = shown(finished)
    assert sorted(titles(report)) == ["Three days old", "True now"]
    assert report.dropped == 1
    assert report.results[0].dropped == 1


def test_the_cutoff_is_exactly_recent_days_and_later_times_are_kept():
    exact = aged("Exactly at the cutoff", days=RECENT_DAYS)
    older = aged(
        "One second older",
        moment=TAKEN - timedelta(days=RECENT_DAYS, seconds=1),
    )
    later = aged("After the scan", moment=TAKEN + timedelta(hours=2))
    report = shown(timed([h.result(h.NAMES[0], exact, older, later)]))
    assert sorted(titles(report)) == [
        "After the scan",
        "Exactly at the cutoff",
    ]
    assert report.dropped == 1


def test_a_time_with_no_zone_is_read_as_utc_and_never_raises():
    naive_new = aged("Naive and new", moment=datetime(2026, 11, 19, 12))
    naive_old = aged("Naive and old", moment=datetime(2026, 11, 1, 12))
    report = shown(timed([h.result(h.NAMES[0], naive_new, naive_old)]))
    assert titles(report) == ["Naive and new"]
    assert printed(timed([h.result(h.NAMES[0], naive_old)]))


def test_a_finding_of_severity_ok_is_never_dropped():
    calm = aged("All fine long ago", Severity.OK, days=20)
    report = shown(timed([h.result(h.NAMES[0], calm)]))
    assert titles(report) == ["All fine long ago"]
    assert report.dropped == 0


def test_the_dropped_count_names_the_problems():
    finished = timed(
        [
            h.result(
                h.NAMES[0],
                aged("Old problem", Severity.BAD, days=12),
                aged("Old warning", days=9),
            ),
            h.result(h.NAMES[1], aged("Old problem two", Severity.BAD, 20)),
        ]
    )
    report = shown(finished)
    assert (report.dropped, report.dropped_problems) == (3, 2)
    first = report.results[0]
    assert (first.dropped, first.dropped_problems) == (2, 1)


# --- the verdict --------------------------------------------------------


def test_an_old_problem_keeps_the_light_red_and_is_named():
    finished = timed(
        [
            h.result(
                h.NAMES[0],
                aged("Old problem", Severity.BAD, days=10),
                aged("Warning today", days=0),
            )
        ]
    )
    words = verdict.of_report(shown(finished))
    assert words.lamp is Light.RED
    assert words.sentence == (
        "One recent thing needs attention. One older problem is hidden."
    )


def test_only_old_findings_say_nothing_new_under_a_red_light():
    old = aged("Old problem", Severity.BAD, days=10)
    finished = timed([h.result(h.NAMES[0], old), h.result(h.NAMES[1])])
    words = verdict.of_report(shown(finished))
    assert words.lamp is Light.RED
    assert words.sentence == (
        "Nothing new in the last 7 days. One older problem is hidden."
    )


def test_with_a_failed_check_nothing_new_is_said_of_the_checks_that_ran():
    old = aged("Old problem", Severity.BAD, days=10)
    finished = timed(
        [
            h.result(h.NAMES[0], old),
            h.result(h.NAMES[1], reason="Refused"),
        ]
    )
    words = verdict.of_report(shown(finished))
    assert words.lamp is Light.RED
    assert words.sentence == (
        "Nothing new in the last 7 days in the checks that ran. "
        "One older problem is hidden."
    )
    assert f"{h.NAMES[1]}: Could not check." in printed(finished)


def test_the_hidden_phrase_names_the_seriousness():
    phrase = verdict.hidden_phrase
    assert phrase(1, 0) == "One older warning is hidden."
    assert phrase(3, 0) == "Three older warnings are hidden."
    assert phrase(1, 1) == "One older problem is hidden."
    assert phrase(2, 2) == "Two older problems are hidden."
    assert phrase(3, 1) == (
        "Three older results are hidden, including a problem."
    )
    assert phrase(4, 2) == (
        "Four older results are hidden, including two problems."
    )


def test_two_recent_things_read_in_the_plural():
    finished = timed(
        [
            h.result(
                h.NAMES[0],
                aged("New one", days=1),
                aged("New two", days=2),
                aged("Old one", days=9),
            )
        ]
    )
    assert verdict.of_report(shown(finished)).sentence == (
        "Two recent things need attention. One older warning is hidden."
    )


# --- show-all and a scan with no time are today's behaviour ------------


def mixed_results():
    return [
        h.result(
            h.NAMES[0],
            aged("Old problem", Severity.BAD, days=10),
            aged("Warning today", days=0),
            aged("True now"),
        ),
        h.result(h.NAMES[1], aged("Old warning", days=15)),
        h.result(h.NAMES[2], reason="Refused"),
        h.result(h.NAMES[3]),
    ]


def todays_text(finished):
    """What the program printed before this ticket: no cutoff at all."""
    report = scan.build_report(finished.checks, finished.answers, True)
    return textview.render_report(report)


def test_show_all_and_a_scan_with_no_time_equal_todays_output():
    with_time = timed(mixed_results())
    without_time = h.scan_of(mixed_results())
    today = todays_text(with_time)
    assert "Old problem" in today and "Old warning" in today
    assert printed(with_time, show_all=True) == today
    assert printed(without_time) == today
    assert printed(with_time) != today
    for finished, show_all in ((with_time, True), (without_time, False)):
        report = shown(finished, show_all=show_all)
        before = scan.build_report(
            finished.checks, finished.answers, True
        ).shown()
        assert verdict.of_report(report) == verdict.of_report(before)
        assert report.light is before.light
        assert report.findings == before.findings


# --- the time is data, read once ----------------------------------------


def test_scan_pc_reads_the_clock_once_before_the_first_check():
    events = []

    def clock():
        events.append("clock")
        return TAKEN

    def collect(runner):
        events.append("check")
        return h.ok([])

    checks = (
        scan.Check("One", collect, lambda answer: h.result("One")),
        scan.Check("Two", collect, lambda answer: h.result("Two")),
    )
    finished = scan.scan_pc(checks, now=clock)
    assert finished.taken == TAKEN
    assert events == ["clock", "check", "check"]


def test_scan_pc_takes_a_utc_time_from_the_real_clock_by_default():
    checks = (scan.Check("One", lambda r: h.ok([]), lambda a: h.result("x")),)
    finished = scan.scan_pc(checks)
    assert finished.taken.utcoffset() == timedelta(0)


def test_build_report_and_a_direct_scan_keep_showing_everything():
    report = scan.build_report(
        timed(mixed_results()).checks, timed(mixed_results()).answers
    )
    assert report.since is None
    assert scan.report_of(h.scan_of(mixed_results())).since is None
    assert scan.report_of(timed(mixed_results())).since == (
        TAKEN - timedelta(days=RECENT_DAYS)
    )
