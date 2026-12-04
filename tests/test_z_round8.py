"""Z1 to Z4 (review round 8): views build hidden text from raw results."""

from __future__ import annotations

import dataclasses

import pytest
from builders import ok, service_failure
from test_command_boundary import EXE, app_event, app_events, run_with
from test_y_round7 import crash_titles_of

from streammedic import textview
from streammedic.model import CheckResult, NotSafeError, Report
from streammedic.rules import services

INVENTED = "Corvin Ledger"


def raw_result():
    records = [service_failure(INVENTED, day) for day in (10, 11, 12)]
    return services.evaluate(ok(records))


def hidden(report):
    written = []
    code = textview.print_report(report, written.append)
    return code, "".join(written)


def test_z1_a_named_result_handed_to_the_conversion_is_refused():
    named = raw_result().shown(hidden=False)
    with pytest.raises(NotSafeError):
        CheckResult.shown(named, True)
    with pytest.raises(NotSafeError):
        Report((named,)).shown()
    code, text = hidden(Report((named,)))
    assert code == 1 and INVENTED not in text


def test_z1_a_view_takes_only_a_raw_report():
    shown = Report((raw_result(),)).shown()
    with pytest.raises(NotSafeError):
        textview.render_report(shown)
    code, text = hidden(shown)
    assert code == 1 and INVENTED not in text


def test_z2_changing_the_callers_lists_after_conversion_changes_nothing():
    raw = raw_result()
    findings = list(raw.findings)
    steps = list(findings[0].do)
    finding = dataclasses.replace(findings[0], do=steps)
    results = [dataclasses.replace(raw, findings=[finding])]
    report = Report(results)
    shown = report.shown()
    steps.append(INVENTED)
    results.append(raw_result().shown(hidden=False))
    assert type(shown.results) is tuple
    assert all(type(item.do) is tuple for item in shown.results[0].findings)
    assert INVENTED not in str(shown.results)


def test_z2_replace_on_what_a_caller_holds_cannot_show_outside_text():
    shown = Report((raw_result(),)).shown()
    named = raw_result().shown(hidden=False)
    for value in (
        dataclasses.replace(shown, results=(named,)),
        dataclasses.replace(shown, hidden=True),
        Report((dataclasses.replace(named, notes=(INVENTED,)),)),
    ):
        code, text = hidden(value)
        assert code == 1 and INVENTED not in text
    with pytest.raises(NotSafeError):
        dataclasses.replace(raw_result(), notes=(INVENTED,))


needs_powershell = pytest.mark.skipif(
    EXE is None or not EXE.is_file(), reason="Windows PowerShell is absent"
)


def _crashes_with_paths(pairs):
    return app_events(
        app_event(path, day, name=name)
        for day, (name, path) in enumerate(pairs, start=1)
    )


@needs_powershell
def test_z3_a_padded_name_is_matched_to_its_own_folder():
    from streammedic.collectors import crashes as collector
    from streammedic.rules import crashes

    sep = chr(92)
    demo = sep.join(["D:", "Demo", "svchost.exe"])
    system = sep.join(["C:", "Windows", "System32", "svchost.exe"])
    pairs = [(" svchost.exe", demo)] * 2 + [("svchost.exe", system)] * 3
    result = collector.collect(runner=run_with(_crashes_with_paths(pairs)))
    assert result.ok, result.reason
    assert [r["system"] for r in result.records][:2] == [False, False]
    assert crashes.evaluate(result).findings == ()


@needs_powershell
def test_z4_a_leading_non_breaking_space_is_part_of_the_name():
    _result, titles = crash_titles_of([" chrome.exe"] * 5)
    assert titles == ["A program keeps crashing"]


def test_z2_appending_to_the_callers_notes_list_changes_nothing():
    notes = []
    raw = dataclasses.replace(raw_result(), notes=notes)
    shown = raw.shown(hidden=True)
    before = textview.render_report(Report((raw,)))
    notes.append(INVENTED)
    assert shown.notes == ()
    assert INVENTED not in str(shown)
    assert INVENTED not in textview.render_report(Report((raw,)))
    assert textview.render_report(Report((raw,))) == before


@needs_powershell
def test_z3_a_file_name_with_a_leading_space_is_matched_to_its_folder():
    from streammedic.collectors import crashes as collector
    from streammedic.rules import crashes

    sep = chr(92)
    demo = sep.join(["D:", "Demo", " svchost.exe"])
    system = sep.join(["C:", "Windows", "System32", "svchost.exe"])
    pairs = [(" svchost.exe", demo)] * 2 + [("svchost.exe", system)] * 3
    result = collector.collect(runner=run_with(_crashes_with_paths(pairs)))
    assert result.ok, result.reason
    assert [r["system"] for r in result.records][:2] == [False, False]
    titles = [item.title for item in crashes.evaluate(result).findings]
    assert not any("Windows component" in t for t in titles)
