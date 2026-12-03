"""The PowerShell helper: command line, parsing and failure handling."""

import os
import sys
import time
from pathlib import Path

from pchealth import powershell
from pchealth.powershell import ProcessOutput

# A made-up system folder on the local C: drive, joined from pieces.
FAKE_SYSTEM = os.path.join("C:" + os.sep, "Example", "Windows", "System32")


def fake_runner(stdout=b"", exit_code=0, timed_out=False):
    calls = []

    def runner(args, timeout):
        calls.append((args, timeout))
        return ProcessOutput(exit_code, stdout, timed_out)

    runner.calls = calls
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
    result = powershell.run_json("Get-Date", 7, runner=runner)
    assert result.ok and result.records == []
    args, timeout = runner.calls[0]
    assert timeout == 7
    assert args[1:4] == ["-NoProfile", "-NonInteractive", "-Command"]
    assert args[4] == powershell.script_for("Get-Date")


def test_a_windows_folder_on_the_network_is_never_touched(monkeypatch):
    touched = []
    server = os.sep * 2 + os.path.join("fileserver", "Windows", "System32")
    monkeypatch.setattr(powershell, "system_folder", lambda: server)
    monkeypatch.setattr(Path, "is_file", lambda self: touched.append(self))
    runner = fake_runner(b"[]")
    result = powershell.run_json("Get-Date", 5, runner=runner)
    assert not result.ok and "not found" in result.reason
    assert touched == [] and runner.calls == []


def test_deeply_nested_output_is_could_not_check(monkeypatch):
    deep = b"[" * 100000 + b"]" * 100000
    result = _run(monkeypatch, fake_runner(deep))
    assert not result.ok and "JSON" in result.reason


def test_the_script_wraps_the_command_in_the_fixed_handler():
    script = powershell.script_for("Get-Date")
    assert script.startswith(powershell.PREFIX)
    assert "$ErrorActionPreference='Stop'" in script
    assert "SilentlyContinue';" in script  # progress bars only
    assert "try{Get-Date}catch{" in script
    assert script.endswith("}")


def test_refused_access_and_other_errors_have_their_own_reasons(monkeypatch):
    denied = _run(monkeypatch, fake_runner(b"", powershell.ACCESS_DENIED_EXIT))
    failed = _run(monkeypatch, fake_runner(b"", powershell.QUERY_FAILED_EXIT))
    assert not denied.ok and denied.reason == powershell.ACCESS_DENIED
    assert not failed.ok and failed.reason == powershell.QUERY_FAILED


def test_missing_executable_is_could_not_check(monkeypatch):
    without_windows_folder(monkeypatch)
    result = powershell.run_json("Get-Date", 5, runner=fake_runner())
    assert not result.ok and result.reason


def _run(monkeypatch, runner):
    with_windows_folder(monkeypatch)
    return powershell.run_json("Get-Date", 5, runner=runner)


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
    def runner(args, timeout):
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
