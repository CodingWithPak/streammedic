"""Ticket 50, fix round 1: the merged services finding says what happened.

When two or more services each reach the warning level they are one
finding. Its words name each service with what Windows recorded for it
(the same phrases as a single finding), so a service that reported an
error and stopped is never called a failure. Its level is unchanged.
"""

from __future__ import annotations

import owner_records as owner
import pytest
import test_scan
import test_views_agree
from builders import ok
from test_false_alarms import at, evaluate, maps, records_of

from streammedic import scan
from streammedic.model import Severity
from streammedic.rules import services

AUDIO = "Windows Audio"
ORCHESTRATOR = owner.ORCHESTRATOR
STEAM = owner.STEAM


def test_a_merged_error_reporter_is_not_called_a_failure():
    records = records_of(7023, 3, name=ORCHESTRATOR)
    records += records_of(7031, 4, start=20, name=AUDIO)
    for hidden in (True, False):
        (item,) = evaluate(records, hidden).findings
        assert item.severity is Severity.WARN
        assert item.title == "2 services had trouble a few times"
        assert item.found.startswith(
            "In the last 30 days, Windows Audio crashed 4 times; Update "
            "Orchestrator Service reported an error and stopped 3 times, "
            "most recently on "
        )
        for text in (item.title, item.found, item.means):
            assert "fail" not in text, text


def test_a_merged_finding_of_one_kind_uses_that_kind_s_meaning():
    records = records_of(7023, 3, name=ORCHESTRATOR)
    records += records_of(7024, 5, start=20, name=STEAM)
    (item,) = evaluate(records).findings
    assert item.found.startswith(
        "In the last 30 days, Steam Client Service reported an error and "
        "stopped 5 times; Update Orchestrator Service reported an error and "
        "stopped 3 times, most recently"
    )
    assert item.means == services._MEANS_ERROR_MANY


def test_a_merged_finding_of_crashes_keeps_the_general_meaning():
    records = records_of(7031, 3, name=AUDIO)
    records += records_of(7034, 4, start=20, name=STEAM)
    (item,) = evaluate(records).findings
    assert item.means == services._MEANS_MERGED
    assert "fail" not in item.means


def test_a_service_of_mixed_kinds_gets_each_count_in_the_merged_list():
    records = records_of(7031, 3, name=AUDIO)
    records += records_of(7000, 1, start=10, name=AUDIO)
    records += records_of(7009, 3, start=20, name=STEAM)
    (item,) = evaluate(records).findings
    assert item.found.startswith(
        "In the last 30 days, Windows Audio crashed 3 times and failed to "
        "start once; Steam Client Service failed to start 3 times, most "
        "recently"
    )


def test_with_hiding_on_unlisted_services_are_counted_by_kind():
    records = records_of(7031, 3, name=AUDIO)
    records += records_of(7023, 3, start=20, name="Zeta Sync")
    records += records_of(7000, 4, start=40, name="Eta Sync")
    (hidden,) = evaluate(records, hidden=True).findings
    assert hidden.title == "3 services had trouble a few times"
    assert hidden.found.startswith(
        "In the last 30 days, Windows Audio crashed 3 times; 2 other "
        "services failed to start 4 times and reported an error and stopped "
        "3 times, most recently"
    )
    assert "Sync" not in hidden.found
    (shown,) = evaluate(records, hidden=False).findings
    assert shown.found.startswith(
        "In the last 30 days, Eta Sync failed to start 4 times; Zeta Sync "
        "reported an error and stopped 3 times; Windows Audio crashed 3 times"
    )


def test_one_unlisted_service_beside_a_listed_one_is_another_service():
    records = records_of(7031, 4, name=AUDIO)
    records += records_of(7023, 3, start=20, name="Zeta Sync")
    (hidden,) = evaluate(records, hidden=True).findings
    assert hidden.found.startswith(
        "In the last 30 days, Windows Audio crashed 4 times; another service "
        "reported an error and stopped 3 times, most recently"
    )


def test_unlisted_services_only_are_named_as_services():
    records = records_of(7023, 3, name="Zeta Sync")
    records += records_of(7023, 4, start=20, name="Eta Sync")
    (hidden,) = evaluate(records, hidden=True).findings
    assert hidden.found.startswith(
        "In the last 30 days, 2 services reported an error and stopped 7 "
        "times in all, most recently"
    )


def test_an_exempt_record_beside_a_merged_finding_is_not_in_it():
    exempt = [
        {**maps("%%50"), "time": at(60 + i)} for i in range(services.BAD_AT)
    ]
    records = exempt + records_of(7023, 3, name=ORCHESTRATOR)
    records += records_of(7031, 3, start=20, name=AUDIO)
    for hidden in (True, False):
        (item,) = evaluate(records, hidden).findings
        assert item.title == "2 services had trouble a few times"
        assert owner.MAPS not in item.found
        assert "3 services" not in item.found


def test_the_merged_level_and_the_bad_split_are_unchanged():
    records = records_of(7031, 9, name=AUDIO)
    records += records_of(7023, 3, start=20, name=ORCHESTRATOR)
    records += records_of(7000, 4, start=40, name=STEAM)
    bad, merged = evaluate(records).findings
    assert bad.severity is Severity.BAD and merged.severity is Severity.WARN
    assert merged.title == "2 other services had trouble a few times"


def test_the_fixtures_hold_no_merged_finding():
    for records in (owner.SERVICE_RECORDS, owner.SANDBOX_RECORDS):
        for item in evaluate(records, hidden=False).findings:
            assert "a few times" not in item.title


def merged_scan():
    records = records_of(7031, 3, name=AUDIO)
    records += records_of(7023, 3, start=20, name="Zeta Sync")
    records += records_of(7000, 4, start=40, name="Eta Sync")
    checks = test_scan.fake_checks(services=ok(records))
    return scan.Scan(checks, scan.collect_all(checks))


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
def test_both_views_show_the_same_merged_finding(qapp, hidden):
    finished = merged_scan()
    in_window = test_views_agree.window_details(qapp, finished, hidden)
    in_text = test_views_agree.text_details(finished, hidden)
    assert in_window == in_text
    titles = [title for title, _found, _steps in in_text[1]]
    assert "3 services had trouble a few times" in titles
