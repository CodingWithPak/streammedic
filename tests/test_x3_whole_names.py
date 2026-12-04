"""X3 (review round 6): names are matched and grouped whole, never cut."""

from __future__ import annotations

import pytest
from builders import app_crash, ok, service_failure
from test_command_boundary import (
    EXE,
    _events,
    app_event,
    app_events,
    run_with,
)

from streammedic.collectors import crashes as crash_collector
from streammedic.collectors import services as service_collector
from streammedic.rules import crashes, services
from streammedic.textlimit import MAX_TEXT_CHARS

LONG_SERVICE = "Windows Audio".ljust(MAX_TEXT_CHARS) + "Lab"
LONG_PROGRAM = "chrome.exe".ljust(MAX_TEXT_CHARS) + "Lab.exe"


def hidden_titles(result):
    return [item.title for item in result.shown(hidden=True).findings]


def test_x3_a_long_service_name_is_not_a_listed_service():
    records = [service_failure(LONG_SERVICE, day) for day in (10, 11, 12)]
    titles = hidden_titles(services.evaluate(ok(records)))
    assert titles and not any("Windows Audio" in t for t in titles)


def test_x3_a_service_name_cut_by_powershell_is_not_listed():
    record = service_failure(LONG_SERVICE)
    record["props"] = [LONG_SERVICE[:MAX_TEXT_CHARS], "2"]
    record["lens"] = [len(LONG_SERVICE), 1]
    titles = hidden_titles(services.evaluate(ok([record] * 3)))
    assert titles and not any("Windows Audio" in t for t in titles)


def test_x3_long_service_names_are_grouped_by_the_whole_name():
    first = "Example Relay".ljust(MAX_TEXT_CHARS) + "One"
    second = "Example Relay".ljust(MAX_TEXT_CHARS) + "Two"
    records = [service_failure(first, 10), service_failure(first, 11)]
    records += [service_failure(second, 12), service_failure(second, 13)]
    assert services.evaluate(ok(records)).findings == ()


def test_x3_a_long_program_name_is_not_a_listed_program():
    records = [app_crash(LONG_PROGRAM, day) for day in range(1, 6)]
    titles = hidden_titles(crashes.evaluate(ok(records)))
    assert titles and not any("chrome.exe" in t for t in titles)


def test_x3_a_program_name_cut_by_powershell_is_not_listed():
    record = app_crash(LONG_PROGRAM[:MAX_TEXT_CHARS])
    record["app_len"] = len(LONG_PROGRAM)
    titles = hidden_titles(crashes.evaluate(ok([record] * 5)))
    assert titles and not any("chrome.exe" in t for t in titles)


needs_powershell = pytest.mark.skipif(
    EXE is None or not EXE.is_file(), reason="Windows PowerShell is absent"
)


@needs_powershell
def test_x3_the_crashes_command_says_the_full_length():
    events = [app_event(LONG_PROGRAM, day) for day in range(1, 6)]
    result = crash_collector.collect(runner=run_with(app_events(events)))
    assert result.ok, result.reason
    for record in result.records:
        assert len(record["app"]) == MAX_TEXT_CHARS
        assert record["app_len"] == len(LONG_PROGRAM)
    titles = hidden_titles(crashes.evaluate(result))
    assert titles and not any("chrome.exe" in t for t in titles)


@needs_powershell
def test_x3_the_services_command_says_the_full_length():
    event = (
        "[pscustomobject]@{TimeCreated=[datetime]'2026-11-1%d';Id=7031;"
        "Properties=@([pscustomobject]@{Value='" + LONG_SERVICE + "'},"
        "[pscustomobject]@{Value='2'})}"
    )
    events = ",".join(event % day for day in range(1, 4))
    result = service_collector.collect(
        runner=run_with(_events("@(" + events + ")"))
    )
    assert result.ok, result.reason
    for record in result.records:
        assert [len(p) for p in record["props"]] == [MAX_TEXT_CHARS, 1]
        assert record["lens"] == [len(LONG_SERVICE), 1]
    titles = hidden_titles(services.evaluate(result))
    assert titles and not any("Windows Audio" in t for t in titles)
