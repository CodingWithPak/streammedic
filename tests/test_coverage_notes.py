"""A check that may have missed entries says so, in both views.

Review round 1, finding 9: a busy Application log could push a blue
screen past a shared entry cap. The two kinds of event are now separate
queries; a query that reaches its cap marks the answer incomplete, and
the check's result carries a note that both views show.
"""

import importlib

import pytest
import windowhelpers as h
from builders import BLUE_SCREEN_PROVIDER, ok


from test_command_boundary import EXE, run_with

from streammedic import lookback, powershell, scan, textview
from streammedic.collectors import crashes as crashes_collector
from streammedic.collectors import disk_memory as disk_collector
from streammedic.collectors import services as services_collector
from streammedic.model import Status
from streammedic.powershell import PsResult
from streammedic.rules import _common, crashes, disk_memory, services

needs_powershell = pytest.mark.skipif(
    EXE is None or not EXE.is_file(), reason="Windows PowerShell is absent"
)


def crashes_check(answer):
    return (scan.Check(crashes.NAME, lambda runner: answer, crashes.evaluate),)


# --- review round 1, finding 9, at the command boundary --------------
#
# Review round 2 (R7): the first regression test handed the rule all the
# records, so it passed with the original bug. This one runs the real
# commands through Windows PowerShell against a stand-in Get-WinEvent
# that holds 200 recent application crashes and one older blue screen,
# and that honours -MaxEvents the way the real cmdlet does: newest
# first, across every log asked for, at most that many.

# The original single query (before review round 1), kept here only to
# show the bug: both logs in one query, one cap of 200.
ORIGINAL_SINGLE_QUERY = (
    "$s=(Get-Date).AddDays(-30); "
    "$f=@(@{LogName='System';Id=41,1001,6008;StartTime=$s}, "
    "@{LogName='Application';Id=1000,1002;StartTime=$s}); "
    "ConvertTo-Json -Compress -InputObject @( "
    "Get-WinEvent -FilterHashtable $f -MaxEvents 200 | ForEach-Object { "
    "[pscustomobject]@{time=$_.TimeCreated.ToString('o');log=$_.LogName; "
    "id=[int]$_.Id;provider=$_.ProviderName} })"
)

BUSY_LOG = (
    "function Get-WinEvent { [CmdletBinding()] "
    "param($FilterHashtable, $MaxEvents) "
    "$now=Get-Date; "
    "$store=@([pscustomobject]@{LogName='System';"
    "TimeCreated=$now.AddDays(-3);Id=1001;"
    "ProviderName='" + BLUE_SCREEN_PROVIDER + "';"
    "Properties=@([pscustomobject]@{Value='0x0000003b'})}); "
    "$store+=@(1..200 | ForEach-Object { [pscustomobject]@{"
    "LogName='Application';TimeCreated=$now.AddDays(-1).AddMinutes(-$_);"
    "Id=1000;ProviderName='Application Error';"
    "Properties=@([pscustomobject]@{Value=('program' + $_ + '.exe')})} }); "
    "$logs=@($FilterHashtable | ForEach-Object { $_.LogName }); "
    "@($store | Where-Object { $logs -contains $_.LogName } "
    "| Sort-Object TimeCreated -Descending "
    "| Select-Object -First $MaxEvents) };"
)


def _blue_screens(records):
    return [r for r in records if r.get("id") == 1001]


@needs_powershell
def test_review_9_the_split_queries_keep_a_blue_screen_the_single_one_lost():
    runner = run_with(BUSY_LOG)
    before = powershell.run_json(
        ORIGINAL_SINGLE_QUERY,
        30,
        runner=runner,
        modules=crashes_collector.MODULES,
    )
    assert before.ok, before.reason
    assert len(before.records) == 200
    assert _blue_screens(before.records) == []

    after = crashes_collector.collect(runner=runner)
    assert after.ok, after.reason
    assert len(after.records) == 201
    assert len(_blue_screens(after.records)) == 1
    (result,) = scan.run(crashes_check(after)).results
    assert result.status is Status.BAD
    assert "blue screen" in result.findings[0].title


def test_a_query_at_its_cap_adds_the_incomplete_note():
    answer = PsResult(ok=True, records=[], incomplete=True)
    (result,) = scan.run(crashes_check(answer)).results
    assert result.status is Status.OK
    assert result.notes == (scan.INCOMPLETE,)


def test_a_complete_answer_has_no_note():
    (result,) = scan.run(crashes_check(ok([]))).results
    assert result.notes == ()


def test_could_not_check_gets_no_incomplete_note():
    answer = PsResult(ok=False, reason="no", incomplete=True)
    (result,) = scan.run(crashes_check(answer)).results
    assert result.status is Status.COULD_NOT_CHECK and result.notes == ()


def test_the_text_view_shows_the_note():
    answer = PsResult(ok=True, records=[], incomplete=True)
    report = scan.run(crashes_check(answer))
    text = textview.render_report(report)
    assert "Note: " + scan.INCOMPLETE in text


def test_the_window_shows_the_note(qapp):
    result = h.result("Crashes").with_note(scan.INCOMPLETE)
    window = h.start(qapp, h.Scanner(h.scan_of([result])))
    try:
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        assert scan.INCOMPLETE in h.texts(window)
    finally:
        window.close()


# --- the look-back window is said once (clean-code point C6) ---------


@pytest.fixture
def seven_days(monkeypatch):
    modules = (
        _common,
        crashes_collector,
        services_collector,
        disk_collector,
        crashes,
        services,
        disk_memory,
    )
    monkeypatch.setattr(lookback, "LOOK_BACK_DAYS", 7)
    try:
        yield [importlib.reload(module) for module in modules]
    finally:
        monkeypatch.undo()
        for module in modules:
            importlib.reload(module)


def test_c6_changing_the_one_value_changes_the_queries_and_the_words(
    seven_days,
):
    _, crash_q, service_q, disk_q, crash_r, service_r, disk_r = seven_days
    for query in (crash_q, service_q, disk_q):
        assert "AddDays(-7)" in query.COMMAND
        assert "AddDays(-30)" not in query.COMMAND
    assert "7 days" in crash_r.OK_LINE
    assert "7 days" in crash_r.BELOW_WARNING_LINE
    assert "7 days" in service_r.OK_LINE
    found = disk_r.evaluate(ok([{"kind": "lowmemory", "time": "2026-11-10"}]))
    assert "last 7 days" in found.findings[0].found


# --- review round 2 (R8): the note claims only what the query proves --


def test_r8_the_note_does_not_claim_that_more_entries_exist():
    # Exactly 200 matching events and no more is complete coverage, yet
    # the query reaches its cap; the note may only say what is known.
    note = scan.INCOMPLETE.casefold()
    assert "holds more" not in note
    assert "reached its entry limit" in note
    assert "may have missed" in note
