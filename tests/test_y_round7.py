"""Y1 to Y4 (review round 7): safe values stay closed; one name identity."""

from __future__ import annotations

import pytest
from builders import ok, service_failure
from test_command_boundary import (
    EXE,
    _events,
    app_event,
    app_events,
    run_with,
)

from streammedic import textview
from streammedic.collectors import crashes as crash_collector
from streammedic.collectors import services as service_collector
from streammedic.model import Note, Report, ToolNote
from streammedic.rules import crashes, services
from streammedic.textlimit import MAX_TEXT_CHARS

INVENTED = "Marlow Bridge"


def raw_result():
    records = [service_failure("Windows Audio", day) for day in (10, 11, 12)]
    return services.evaluate(ok(records))


# --- Y1: no free text can be attached to a safe result ----------------


def test_y1_a_note_of_free_text_cannot_be_added_to_a_safe_result():
    with pytest.raises(TypeError):
        raw_result().with_note(INVENTED)
    with pytest.raises(TypeError):
        ToolNote(INVENTED)


def test_y1_the_text_view_never_prints_an_added_note():
    written = []
    try:
        result = raw_result().with_note(INVENTED)
    except TypeError:
        result = raw_result()
    textview.print_report(Report((result,)), written.append)
    assert INVENTED not in "".join(written)


def test_y1_a_tool_note_is_chosen_by_name_and_its_text_is_fixed():
    note = ToolNote(Note.INCOMPLETE)
    assert str(note) == Note.INCOMPLETE.value
    unread = ToolNote(Note.HEALTH_UNREAD, 2)
    assert unread == "The health of two disks could not be read."
    with pytest.raises(TypeError):
        ToolNote(Note.HEALTH_UNREAD, "two")


# --- Y2 to Y4: through the real commands ------------------------------

needs_powershell = pytest.mark.skipif(
    EXE is None or not EXE.is_file(), reason="Windows PowerShell is absent"
)


def _service_events(names):
    event = (
        "[pscustomobject]@{TimeCreated=[datetime]'2026-11-%02d';Id=7031;"
        "Properties=@([pscustomobject]@{Value='%s'},"
        "[pscustomobject]@{Value='2'})}"
    )
    events = ",".join(
        event % (day, name) for day, name in enumerate(names, start=1)
    )
    return _events("@(" + events + ")")


def service_titles(names):
    result = service_collector.collect(runner=run_with(_service_events(names)))
    assert result.ok, result.reason
    found = services.evaluate(result).shown(hidden=True)
    return result, [item.title for item in found.findings]


def crash_titles(path, count=5):
    return crash_titles_of([path] * count)


@needs_powershell
def test_y2_two_long_names_with_one_prefix_are_tallied_apart():
    one, two = "a" * MAX_TEXT_CHARS + "One", "a" * MAX_TEXT_CHARS + "Two"
    result, titles = service_titles([one, one, two, two])
    assert titles == []
    assert all("ids" in record for record in result.records)


@needs_powershell
def test_y3_an_internal_double_space_is_a_different_name():
    assert service_titles(["Café Sync"] * 2 + ["Café  Sync"] * 2)[1] == []


@needs_powershell
def test_y4_an_outer_space_leaves_a_listed_program_listed():
    _result, titles = crash_titles(" chrome.exe")
    assert titles == ["The program chrome.exe keeps crashing"]


@needs_powershell
@pytest.mark.parametrize(
    "first, second",
    [
        ("Delta Sync", "Delta  Sync"),
        ("Delta Sync", "Delta Sync".replace("y", "у")),
        ("b" * MAX_TEXT_CHARS + "x", "b" * MAX_TEXT_CHARS + "y"),
    ],
    ids=["double space", "look-alike", "beyond the cap"],
)
def test_y_different_names_are_never_tallied_together(first, second):
    assert service_titles([first, first, second, second])[1] == []
    # The same name seen four times is always one tally.
    assert len(service_titles([second] * 4)[1]) == 1
    assert len(service_titles([first, " " + first, first + " ", first])[1])


@needs_powershell
def test_y_the_digest_is_never_shown():
    name = "Delta Sync"
    result, _titles = service_titles([name] * 4)
    digest = result.records[0]["ids"][0]
    for named in (False, True):
        assert digest not in textview.render_report(
            Report((services.evaluate(result),), not named)
        )
        assert digest.lower() not in textview.render_report(
            Report((services.evaluate(result),), not named)
        )


@needs_powershell
def test_y_ascii_case_is_one_name_but_a_kelvin_sign_is_another():
    # Windows names ignore case, so these two are one program; the
    # Kelvin sign only looks like a K and is another name.
    result, titles = crash_titles_of(["Kiosk.exe"] * 3 + ["KIOSK.EXE"] * 2)
    assert titles == ["A program keeps crashing"]
    assert len({record["app_id"] for record in result.records}) == 1
    kelvin = "Kiosk.exe"  # starts with the Kelvin sign
    result, titles = crash_titles_of(["Kiosk.exe"] * 3 + [kelvin] * 2)
    assert titles == []
    assert len({record["app_id"] for record in result.records}) == 2


def crash_titles_of(paths):
    events = [app_event(path, day) for day, path in enumerate(paths, 1)]
    result = crash_collector.collect(runner=run_with(app_events(events)))
    assert result.ok, result.reason
    found = crashes.evaluate(result).shown(hidden=True)
    return result, [item.title for item in found.findings]
