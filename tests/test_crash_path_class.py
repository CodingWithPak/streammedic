"""The class check for the crashes command's program path.

One rule, from the owner's record in ``TODO.md``: the path is read from
one event property; one normalised value is made of it (ASCII spaces
and tabs trimmed from both ends, only the letters A to Z put in lower
case); the name, its length, its digest and the folder check all come
from that value; values are compared ordinally.

Each row runs the real command through real PowerShell on stub events
laid out as Windows writes them, three crashes of path ``a`` and two
freezes of path ``b``, so five events reach the repeat level only when
they are tallied as one program.
"""

from __future__ import annotations

import hashlib

import pytest
from builders import app_crash, app_fields, ok
from identities import unc, win
from test_command_boundary import pytestmark  # noqa: F401
from test_command_boundary import app_event, app_events, run_with

from streammedic import powershell
from streammedic.collectors import crashes as collector
from streammedic.rules import crashes as rules
from streammedic.textlimit import MAX_TEXT_CHARS

CRASHES_OF_A = 3
FREEZES_OF_B = 2

SYSTEM = powershell.windows_system_folder() or win("C:", "Windows", "System32")
WINDOWS = SYSTEM.rsplit("\\", 1)[0]
DEMO = win("D:", "Demo")
LONG = "b" * 120 + ".exe"


def normalised(text):
    """The one value the command makes of a path."""
    trimmed = text.strip(" \t")
    return "".join(c.lower() if "A" <= c <= "Z" else c for c in trimmed)


SYSTEM_FOLDERS = {
    normalised(folder)
    for folder in (WINDOWS, SYSTEM, win(WINDOWS, "SysWOW64"))
}


def expected_fields(path):
    """``app``, ``app_len``, ``app_id`` and ``system``, all from one value."""
    value = normalised(path)
    cut = max(value.rfind("\\"), value.rfind("/"))
    name = value[cut + 1 :]
    folder = value[:cut] if cut >= 0 else None
    return {
        "app": name[:MAX_TEXT_CHARS],
        "app_len": len(name),
        "app_id": hashlib.sha256(name.encode("utf-8")).hexdigest(),
        "system": None if folder is None else folder in SYSTEM_FOLDERS,
    }


# The rules' records must be ones the command can return.
def test_the_rule_tests_builder_returns_what_the_command_returns():
    for row_param in ROWS:
        for path in row_param.values[:2]:
            fields = expected_fields(path)
            del fields["system"]
            assert app_fields(path) == fields


def run_rows(a, b, name):
    events = [(1000, a)] * CRASHES_OF_A + [(1002, b)] * FREEZES_OF_B
    stubs = app_events(
        app_event(path, day, event_id, name)
        for day, (event_id, path) in enumerate(events, start=1)
    )
    return collector.collect(runner=run_with(stubs))


def row(label, a, b, same, name=None):
    return pytest.param(a, b, name, same, id=label)


SVCHOST = win(SYSTEM, "svchost.exe")
EDITOR = win(DEMO, "editor.exe")
SHARE = unc("fileserver", "apps", "svchost.exe")
ROWS = [
    row("trailing tab", SVCHOST + "\t", SVCHOST, True),
    row("trailing space", EDITOR + " ", EDITOR, True),
    row("several of each", EDITOR + " \t\t  \t", EDITOR, True),
    row("leading spaces", "   " + EDITOR, EDITOR, True),
    row("padded system path", " \t" + SVCHOST + "\t ", SVCHOST, True),
    row(
        "A to Z",
        win(DEMO, "ABCDEFGHIJKLMNOPQRSTUVWXYZ.EXE"),
        win(DEMO, "abcdefghijklmnopqrstuvwxyz.exe"),
        True,
    ),
    row(
        "system folder case",
        win(SYSTEM.upper(), "SVCHOST.EXE"),
        win(SYSTEM.lower(), "svchost.exe"),
        True,
    ),
    row("network path", SHARE + "\t", SHARE, True),
    row("soft hyphen", win(SYSTEM, "svchos­t.exe"), SVCHOST, False),
    row(
        "no-break space",
        win(DEMO, "my app.exe"),
        win(DEMO, "my app.exe"),
        False,
    ),
    row("trailing no-break space", EDITOR + " ", EDITOR, False),
    row("zero-width space", win(DEMO, "edi​tor.exe"), EDITOR, False),
    row(
        "empty path with a name",
        "",
        "",
        True,
        name="editor.exe",
    ),
    row("longer than the limit", win(DEMO, LONG), win(DEMO, LONG), True),
    row(
        "differs past the limit",
        win(DEMO, "c" * 100 + "x.exe"),
        win(DEMO, "c" * 100 + "y.exe"),
        False,
    ),
    row(
        "dotted capital I",
        win(DEMO, "İnstaller.exe"),
        win(DEMO, "installer.exe"),
        False,
    ),
    row("dotless i", win(DEMO, "fıle.exe"), win(DEMO, "FILE.exe"), False),
    row(
        "sharp s",
        win(DEMO, "straße.exe"),
        win(DEMO, "STRASSE.EXE"),
        False,
    ),
    row(
        "Kelvin sign",
        win(DEMO, "Kiosk.exe"),
        win(DEMO, "Kiosk.exe"),
        False,
    ),
]


@pytest.mark.parametrize("a, b, name, same", ROWS)
def test_class_check_one_normalised_path_value(a, b, name, same):
    assert (normalised(a) == normalised(b)) is same  # the table itself

    result = run_rows(a, b, name)

    # 1. The characters of an input never stop the check.
    assert result.ok, result.reason
    assert len(result.records) == CRASHES_OF_A + FREEZES_OF_B
    # 4. Name, length, digest and folder check come from one value.
    fields = ("app", "app_len", "app_id", "system")
    paths = [a] * CRASHES_OF_A + [b] * FREEZES_OF_B
    for record, path in zip(result.records, paths):
        assert {key: record[key] for key in fields} == expected_fields(path)
    # 2 and 3. Equal values are one tally; different values are two.
    # Every event is counted, a nameless one too.
    assert len(rules.evaluate(result).findings) == int(same)


NAMELESS_TITLE = "A program keeps crashing"


def test_a_crash_with_an_empty_path_is_counted_through_the_command():
    events = [app_event("", day, name="editor.exe") for day in range(1, 6)]
    result = collector.collect(runner=run_with(app_events(events)))
    assert result.ok, result.reason
    assert [record["app"] for record in result.records] == [""] * 5
    checked = rules.evaluate(result)
    assert [item.title for item in checked.findings] == [NAMELESS_TITLE]
    for named in (False, True):
        shown = checked.shown(hidden=not named)
        assert [item.title for item in shown.findings] == [NAMELESS_TITLE]
        assert "editor" not in str(shown)


def test_one_crash_with_an_empty_path_is_not_read_as_none_recorded():
    checked = rules.evaluate(ok([app_crash("")]))
    assert checked.ok_line == rules.BELOW_WARNING_LINE
    five = rules.evaluate(ok([app_crash("", day) for day in range(1, 6)]))
    assert [item.title for item in five.findings] == [NAMELESS_TITLE]
