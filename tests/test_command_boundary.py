"""The real commands, run through real Windows PowerShell, with stubs.

Each test puts small stand-in functions in front of a collector's real
command. A function of the same name wins over the real cmdlet, so the
stand-in can fail the way a refused query fails: with an error that
PowerShell would otherwise only report and carry on past. The command,
the error handling and the parsing are all the real ones.

Nothing real is read: every cmdlet a command calls is stubbed. The
tests are skipped where Windows PowerShell is not installed.
"""

import os
import re

import pytest

from streammedic import powershell
from streammedic.collectors import crashes, devices, disk_memory, services
from streammedic.rules import crashes as crash_rules
from streammedic.textlimit import MAX_TEXT_CHARS

EXE = powershell.powershell_path()
pytestmark = pytest.mark.skipif(
    EXE is None or not EXE.is_file(), reason="Windows PowerShell is absent"
)

LIMIT = 30


def _stub(name, params, body):
    return f"function {name} {{ [CmdletBinding()] param({params}) {body} }};"


DENIED = (
    "Write-Error -Message 'Access is denied.' "
    "-Category PermissionDenied -ErrorId 'AccessDenied'"
)
NO_EVENTS = (
    "Write-Error -Message 'No events were found that match the "
    "specified selection criteria.' -Category ObjectNotFound "
    "-ErrorId 'NoMatchingEventsFound'"
)
NO_LOG = (
    "Write-Error -Message 'There is not an event log on the localhost "
    "computer that matches.' -Category ObjectNotFound "
    "-ErrorId 'NoMatchingLogsFound'"
)
EVENT_PARAMS = "$FilterHashtable, $MaxEvents"


def _events(body):
    return _stub("Get-WinEvent", EVENT_PARAMS, body)


# How many properties Windows writes for each application event, and
# which one holds the program's path: Application Error (1000) and
# Application Hang (1002). The first property is the program's name.
APP_LAYOUT = {1000: (15, 10), 1002: (10, 5)}
APP_PROVIDER = {1000: "Application Error", 1002: "Application Hang"}


def ps_text(value):
    """``value`` as a PowerShell expression built from character codes."""
    if not value:
        return "''"
    return "(-join [char[]]@(" + ",".join(str(ord(c)) for c in value) + "))"


def app_event(path, day=10, event_id=1000, name=None):
    """A stub application event, laid out as Windows writes it."""
    count, at = APP_LAYOUT[event_id]
    values = ["0"] * count
    file_name = path.replace("/", "\\").rsplit("\\", 1)[-1]
    values[0], values[at] = file_name if name is None else name, path
    properties = ",".join(
        "[pscustomobject]@{Value=" + ps_text(value) + "}" for value in values
    )
    return (
        f"[pscustomobject]@{{TimeCreated=[datetime]'2026-11-{day:02d}';"
        f"Id={event_id};ProviderName='{APP_PROVIDER[event_id]}';"
        f"Properties=@({properties})}}"
    )


def app_events(events):
    """Stubs that return ``events`` from the Application log only."""
    return _events(
        "if ($FilterHashtable.LogName -eq 'Application') {@("
        + ",".join(events)
        + ")}"
    )


def _healthy_disk_stubs():
    return (
        _stub("Get-PhysicalDisk", "", "@()")
        + _stub("Get-Volume", "", "@()")
        + _stub(
            "Get-CimInstance",
            "$ClassName",
            "[pscustomobject]@{TotalVisibleMemorySize=1000;"
            "FreePhysicalMemory=500}",
        )
    )


# The start of every script: the prefix, the error handler's ``try`` and
# the imports of the command's modules.
_SCRIPT_START = re.compile(
    re.escape(powershell.PREFIX + "try{")
    + r"(?:Import-Module -Name \(\$PSHOME\+'\\Modules\\[A-Za-z0-9.]+'\);)*"
)


def run_with(stubs):
    """A runner that defines ``stubs`` just before the real command.

    The stubs come after the real script's prefix and its imports, so they
    run under the same settings as the real command, with module
    auto-loading off. Defined after the imports, a stub also wins over a
    module command that is itself a function (PnpDevice, Storage).
    """

    def runner(args, timeout, env=None):
        script = args[-1]
        start = _SCRIPT_START.match(script)
        assert start, "the script does not begin with the prefix"
        cut = start.end()
        stubbed = script[:cut] + stubs + script[cut:]
        return powershell.run_process(
            args[:-1] + [stubbed], min(timeout, LIMIT), env=env
        )

    return runner


# --- refused access is never an empty success ----------------------


@pytest.mark.parametrize(
    "module,stubs",
    [
        (devices, _stub("Get-PnpDevice", "[switch]$PresentOnly", DENIED)),
        (crashes, _events(DENIED)),
        (services, _events(DENIED)),
        (
            disk_memory,
            _stub("Get-PhysicalDisk", "", DENIED)
            + _stub("Get-Volume", "", "@()")
            + _events(NO_EVENTS),
        ),
    ],
    ids=["devices", "crashes", "services", "disk_memory"],
)
def test_review_1_access_denied_is_could_not_check(module, stubs):
    result = module.collect(runner=run_with(stubs))
    assert not result.ok
    assert result.records == []
    assert result.reason == powershell.ACCESS_DENIED


def test_any_other_query_error_is_could_not_check():
    result = services.collect(runner=run_with(_events(NO_LOG)))
    assert not result.ok
    assert result.reason == powershell.QUERY_FAILED


# --- "no events" is a normal, empty answer --------------------------


@pytest.mark.parametrize(
    "module,extra",
    [(crashes, ""), (services, ""), (disk_memory, _healthy_disk_stubs())],
    ids=["crashes", "services", "disk_memory"],
)
def test_no_matching_events_is_an_empty_answer(module, extra):
    result = module.collect(runner=run_with(extra + _events(NO_EVENTS)))
    assert result.ok, result.reason
    assert all(record.get("kind") != "lowmemory" for record in result.records)
    if module is not disk_memory:
        assert result.records == []
        assert not result.incomplete


def test_application_names_come_from_the_event_properties():
    event = app_event("\\".join(["C:", "Apps", "editor.exe"]))[:-1] + (
        ";Message='Nombre de la aplicacion con errores: editor.exe'}"
    )
    result = crashes.collect(runner=run_with(app_events([event])))
    assert result.ok, result.reason
    (record,) = result.records
    assert record["app"] == "editor.exe"
    assert record["log"] == "Application"
    assert "message" not in record


def test_review_r6_a_long_path_keeps_its_file_name():
    # Round 2: the 80-character cap was applied before the file name was
    # taken; with this path the cut fell on the last back slash and the
    # five crashes vanished.
    path = "\\".join(["C:", "a" * 76, "editor.exe"])
    assert path[79] == "\\"
    events = [app_event(path, day) for day in range(1, 6)]
    result = crashes.collect(runner=run_with(app_events(events)))
    assert result.ok, result.reason
    assert [record["app"] for record in result.records] == ["editor.exe"] * 5
    found = crash_rules.evaluate(result).shown(hidden=False)
    assert any("editor.exe" in item.title for item in found.findings)


def test_a_long_file_name_is_still_capped():
    name = "b" * 120 + ".exe"
    path = "\\".join(["C:", "x", name])
    result = crashes.collect(runner=run_with(app_events([app_event(path)])))
    assert result.ok, result.reason
    (record,) = result.records
    assert record["app"] == name[:MAX_TEXT_CHARS]


def _crash_events(path):
    """Five crashes of svchost.exe whose path property is ``path``."""
    events = [app_event(path, day, name="svchost.exe") for day in range(1, 6)]
    return app_events(events)


def _crash_titles(path):
    result = crashes.collect(runner=run_with(_crash_events(path)))
    assert result.ok, result.reason
    found = crash_rules.evaluate(result).shown(hidden=True)
    return result.records, [item.title for item in found.findings]


def test_d2_the_collector_says_a_system_folder_component_is_windows():
    root = os.environ.get("SystemRoot", "C:" + chr(92) + "Windows")
    records, titles = _crash_titles(
        chr(92).join([root, "System32", "svchost.exe"])
    )
    assert [record["system"] for record in records] == [True] * 5
    assert "System32" not in str(records)
    assert titles == ["The Windows component svchost.exe keeps crashing"]


def test_d2_the_collector_says_a_component_name_elsewhere_is_a_program():
    records, titles = _crash_titles(
        chr(92).join(["D:", "Demo", "svchost.exe"])
    )
    assert [record["system"] for record in records] == [False] * 5
    assert "Demo" not in str(records)
    assert titles == ["The program svchost.exe keeps crashing"]


def test_d2_with_no_folder_in_the_path_the_class_comes_from_the_name():
    records, titles = _crash_titles("svchost.exe")
    assert [record["system"] for record in records] == [None] * 5
    assert titles == ["The Windows component svchost.exe keeps crashing"]
