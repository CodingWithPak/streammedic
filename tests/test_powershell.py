"""The PowerShell helper: command line, parsing and failure handling."""

import os
import sys
import time
from pathlib import Path

import pytest

from streammedic import powershell
from streammedic.powershell import ProcessOutput

# The one module ``Get-Date`` and ``ConvertTo-Json`` come from.
UTILITY = ("Microsoft.PowerShell.Utility",)

# A made-up system folder on the local C: drive, joined from pieces.
FAKE_SYSTEM = os.path.join("C:" + os.sep, "Example", "Windows", "System32")


def fake_runner(stdout=b"", exit_code=0, timed_out=False):
    calls = []

    def runner(args, timeout, env=None):
        calls.append((args, timeout))
        runner.envs.append(env)
        return ProcessOutput(exit_code, stdout, timed_out)

    runner.calls = calls
    runner.envs = []
    return runner


def with_windows_folder(monkeypatch):
    monkeypatch.setattr(powershell, "system_folder", lambda: FAKE_SYSTEM)
    monkeypatch.setattr(Path, "is_file", lambda self: True)


def without_windows_folder(monkeypatch):
    monkeypatch.setattr(powershell, "system_folder", lambda: None)


def test_executable_is_found_under_the_system_folder(monkeypatch):
    with_windows_folder(monkeypatch)
    path = powershell.powershell_path()
    assert path is not None
    assert path.parts[1:4] == ("Example", "Windows", "System32")
    assert path.name == "powershell.exe"


def test_no_windows_folder_means_no_executable(monkeypatch):
    without_windows_folder(monkeypatch)
    assert powershell.powershell_path() is None


def test_command_line_is_fixed_and_non_interactive(monkeypatch):
    with_windows_folder(monkeypatch)
    runner = fake_runner(b"[]")
    result = powershell.run_json("Get-Date", 7, runner=runner, modules=UTILITY)
    assert result.ok and result.records == []
    args, timeout = runner.calls[0]
    assert timeout == 7
    assert args[1:4] == ["-NoProfile", "-NonInteractive", "-Command"]
    assert args[4] == powershell.script_for("Get-Date", UTILITY)


def test_a_windows_folder_on_the_network_is_never_touched(monkeypatch):
    touched = []
    server = os.sep * 2 + os.path.join("fileserver", "Windows", "System32")
    monkeypatch.setattr(powershell, "system_folder", lambda: server)
    monkeypatch.setattr(Path, "is_file", lambda self: touched.append(self))
    runner = fake_runner(b"[]")
    result = powershell.run_json("Get-Date", 5, runner=runner, modules=UTILITY)
    assert not result.ok and "not found" in result.reason
    assert touched == [] and runner.calls == []


def test_deeply_nested_output_is_could_not_check(monkeypatch):
    deep = b"[" * 100000 + b"]" * 100000
    result = _run(monkeypatch, fake_runner(deep))
    assert not result.ok and "JSON" in result.reason


def test_the_script_wraps_the_command_in_the_fixed_handler():
    script = powershell.script_for("Get-Date", UTILITY)
    assert script.startswith(powershell.PREFIX)
    assert "$ErrorActionPreference='Stop'" in script
    assert "SilentlyContinue';" in script  # progress bars only
    assert "$PSModuleAutoLoadingPreference='None';" in powershell.PREFIX
    imports = powershell.import_lines(UTILITY)
    assert imports == (
        "Import-Module -Name ($PSHOME+'\\Modules\\"
        "Microsoft.PowerShell.Utility');"
    )
    assert "try{" + imports + "Get-Date}catch{" in script
    assert script.endswith("}")


def test_refused_access_and_other_errors_have_their_own_reasons(monkeypatch):
    denied = _run(monkeypatch, fake_runner(b"", powershell.ACCESS_DENIED_EXIT))
    failed = _run(monkeypatch, fake_runner(b"", powershell.QUERY_FAILED_EXIT))
    assert not denied.ok and denied.reason == powershell.ACCESS_DENIED
    assert not failed.ok and failed.reason == powershell.QUERY_FAILED


def test_missing_executable_is_could_not_check(monkeypatch):
    without_windows_folder(monkeypatch)
    result = powershell.run_json(
        "Get-Date", 5, runner=fake_runner(), modules=UTILITY
    )
    assert not result.ok and result.reason


def _run(monkeypatch, runner):
    with_windows_folder(monkeypatch)
    return powershell.run_json("Get-Date", 5, runner=runner, modules=UTILITY)


def test_a_list_of_objects_is_returned(monkeypatch):
    body = b'\xef\xbb\xbf[{"a": 1}, {"a": 2}]\r\n'
    result = _run(monkeypatch, fake_runner(body))
    assert result.ok
    assert result.records == [{"a": 1}, {"a": 2}]


def test_empty_list_is_an_answer_with_no_records(monkeypatch):
    result = _run(monkeypatch, fake_runner(b"[]"))
    assert result.ok and result.records == []


def test_empty_output_is_could_not_check(monkeypatch):
    result = _run(monkeypatch, fake_runner(b"  \r\n"))
    assert not result.ok and "no output" in result.reason


def test_not_json_is_could_not_check(monkeypatch):
    result = _run(monkeypatch, fake_runner(b"EXAMPLE-PC says hello"))
    assert not result.ok and "JSON" in result.reason
    assert "EXAMPLE-PC" not in result.reason


def test_single_object_is_could_not_check(monkeypatch):
    result = _run(monkeypatch, fake_runner(b'{"a": 1}'))
    assert not result.ok and "single object" in result.reason


def test_list_of_non_objects_is_could_not_check(monkeypatch):
    result = _run(monkeypatch, fake_runner(b"[1, 2]"))
    assert not result.ok


def test_timeout_is_could_not_check(monkeypatch):
    result = _run(monkeypatch, fake_runner(timed_out=True))
    assert not result.ok and "time limit" in result.reason


def test_non_zero_exit_is_could_not_check(monkeypatch):
    result = _run(monkeypatch, fake_runner(b"[]", exit_code=3))
    assert not result.ok and "3" in result.reason


def test_runner_that_raises_is_could_not_check(monkeypatch):
    def runner(args, timeout, env=None):
        raise OSError("boom EXAMPLE-PC")

    result = _run(monkeypatch, runner)
    assert not result.ok
    assert "EXAMPLE-PC" not in result.reason


def test_real_process_is_ended_on_timeout():
    started = time.monotonic()
    out = powershell.run_process(
        [sys.executable, "-c", "import time; time.sleep(30)"], 0.5
    )
    assert out.timed_out
    assert time.monotonic() - started < 10


def test_real_process_output_is_captured():
    out = powershell.run_process([sys.executable, "-c", "print('[]')"], 20)
    assert out.exit_code == 0 and out.stdout.strip() == b"[]"
    assert not out.timed_out


# --- the child's own environment (review R1-2) -------------------------

# Invented: a module folder on a share, as a work PC might set it.
SHARE_MODULES = "\\\\" + "example-server" + "\\" + "ps-modules"
INVENTED_PERSONAL = os.path.join("C:" + os.sep, "Example", "Modules")


def test_the_child_gets_no_entry_of_the_parents_module_path(monkeypatch):
    monkeypatch.setenv("PSModulePath", SHARE_MODULES + ";" + INVENTED_PERSONAL)
    runner = fake_runner(b"[]")
    assert _run(monkeypatch, runner).ok
    (env,) = runner.envs
    given = [k for k in env if k.upper() == "PSMODULEPATH"]
    assert given == ["PSModulePath"]
    entries = env["PSModulePath"].split(";")
    assert SHARE_MODULES not in entries and INVENTED_PERSONAL not in entries
    for entry in entries:
        assert entry.lower().startswith(FAKE_SYSTEM.lower() + os.sep), entry


def test_the_child_module_path_is_the_powershell_home_modules(monkeypatch):
    runner = fake_runner(b"[]")
    _run(monkeypatch, runner)
    home = os.path.join(FAKE_SYSTEM, "WindowsPowerShell", "v1.0")
    assert runner.envs[0]["PSModulePath"] == os.path.join(home, "Modules")


def test_the_parents_module_cache_setting_is_not_passed_on(monkeypatch):
    monkeypatch.setenv("PSModuleAnalysisCachePath", SHARE_MODULES)
    runner = fake_runner(b"[]")
    _run(monkeypatch, runner)
    cache = [
        v
        for k, v in runner.envs[0].items()
        if k.upper() == "PSMODULEANALYSISCACHEPATH"
    ]
    assert SHARE_MODULES not in cache


# Invented: a Windows folder a parent might point the child at.
INVENTED_WINDOWS = os.path.join("D:" + os.sep, "Example", "NotWindows")
FAKE_WINDOWS = os.path.dirname(FAKE_SYSTEM)


@pytest.mark.parametrize(
    "spellings",
    [
        ("windir", "SystemRoot"),
        ("WINDIR", "SYSTEMROOT"),
        ("WinDir", "systemroot"),
    ],
    ids=["usual", "capitals", "mixed"],
)
def test_the_windows_folder_settings_come_from_windows(monkeypatch, spellings):
    # Review R3-1: Windows' Storage manifest builds a path from windir.
    monkeypatch.setattr(
        powershell, "windows_folder", lambda: FAKE_WINDOWS, raising=False
    )
    parent = {name: INVENTED_WINDOWS for name in spellings}
    parent["STREAMMEDIC_EXAMPLE_SETTING"] = "kept"
    env = powershell.child_environment(Path(FAKE_SYSTEM), parent)
    for name in ("windir", "SystemRoot"):
        given = [k for k in env if k.upper() == name.upper()]
        assert given == [name], given
        assert env[name] == FAKE_WINDOWS
    assert INVENTED_WINDOWS not in env.values()
    assert env["STREAMMEDIC_EXAMPLE_SETTING"] == "kept"


def test_no_windows_folder_means_no_inherited_windows_folder(monkeypatch):
    monkeypatch.setattr(
        powershell, "windows_folder", lambda: None, raising=False
    )
    parent = {"windir": INVENTED_WINDOWS, "SystemRoot": INVENTED_WINDOWS}
    env = powershell.child_environment(Path(FAKE_SYSTEM), parent)
    assert INVENTED_WINDOWS not in env.values()


def test_the_rest_of_the_environment_is_kept(monkeypatch):
    # PowerShell needs SystemRoot, TEMP and the like to start at all.
    monkeypatch.setenv("STREAMMEDIC_EXAMPLE_SETTING", "kept")
    runner = fake_runner(b"[]")
    _run(monkeypatch, runner)
    assert runner.envs[0]["STREAMMEDIC_EXAMPLE_SETTING"] == "kept"


def test_a_real_child_receives_the_environment_it_is_given():
    shown = "import os; print(os.environ.get('STREAMMEDIC_EXAMPLE', ''))"
    env = dict(os.environ, STREAMMEDIC_EXAMPLE="given")
    out = powershell.run_process([sys.executable, "-c", shown], 20, env=env)
    assert out.stdout.strip() == b"given"


@pytest.mark.skipif(
    powershell.windows_system_folder() is None, reason="needs Windows"
)
def test_real_powershell_searches_no_module_folder_of_the_parent(
    monkeypatch,
):
    monkeypatch.setenv("PSModulePath", SHARE_MODULES)
    listing = (
        "ConvertTo-Json -Compress -InputObject @($env:PSModulePath -split ';'"
        " | ForEach-Object {[pscustomobject]@{Folder=$_}})"
    )
    result = powershell.run_json(listing, 60, modules=UTILITY)
    assert result.ok, result.reason
    folders = [record["Folder"] for record in result.records]
    assert SHARE_MODULES not in folders
    system = powershell.windows_system_folder().lower()
    assert any(folder.lower().startswith(system) for folder in folders)
