"""The four collectors: parsing of hand-written output, and failures."""

import json
import os
import re
from pathlib import Path

import pytest

from streammedic import powershell
from streammedic.collectors import crashes, devices, disk_memory, services
from streammedic.lookback import LOOK_BACK_DAYS
from streammedic.powershell import ProcessOutput
from streammedic.rules._common import clean_text, too_long_length
from streammedic.textlimit import MAX_TEXT_CHARS

# A made-up Windows folder on the local C: drive, joined from pieces.
FAKE_SYSTEM_FOLDER = os.path.join(
    "C:" + os.sep, "Example", "Windows", "System32"
)
FIXTURES = Path(__file__).parent / "fixtures"
COLLECTORS = [
    ("crashes", crashes),
    ("services", services),
    ("devices", devices),
    ("disk_memory", disk_memory),
]
FORBIDDEN_WORDS = (
    "Set-",
    "Stop-",
    "Start-",
    "Remove-",
    "Restart-",
    "Install-",
    "New-",
    "Invoke-Expression",
    "iex ",
    "{0}",
    "%s",
    "{}",
)


@pytest.fixture(autouse=True)
def windows_folder(monkeypatch):
    monkeypatch.setattr(
        powershell, "system_folder", lambda: FAKE_SYSTEM_FOLDER
    )
    monkeypatch.setattr(Path, "is_file", lambda self: True)


def runner_of(stdout=b"", exit_code=0, timed_out=False):
    def runner(args, timeout, env=None):
        return ProcessOutput(exit_code, stdout, timed_out)

    return runner


@pytest.mark.parametrize("name,module", COLLECTORS)
def test_fixture_parses_to_the_expected_records(name, module):
    raw = (FIXTURES / f"{name}.json").read_bytes()
    expected = json.loads(raw)
    result = module.collect(runner=runner_of(raw))
    assert result.ok
    assert result.records == expected
    assert len(result.records) >= 2


@pytest.mark.parametrize("name,module", COLLECTORS)
@pytest.mark.parametrize(
    "stdout,exit_code,timed_out",
    [
        (b"", 0, False),
        (b"not json at all", 0, False),
        (b'{"kind": "disk"}', 0, False),
        (b"[]", 5, False),
        (b"", 0, True),
    ],
)
def test_bad_output_is_could_not_check_and_never_raises(
    name, module, stdout, exit_code, timed_out
):
    result = module.collect(runner=runner_of(stdout, exit_code, timed_out))
    assert not result.ok
    assert result.records == []
    assert result.reason


@pytest.mark.parametrize("name,module", COLLECTORS)
def test_command_is_a_safe_constant(name, module):
    command = module.COMMAND
    assert isinstance(command, str)
    assert 0 < module.TIMEOUT_SECONDS <= 30
    assert "ConvertTo-Json" in command
    assert "@(" in command  # always a list, even for one record
    for word in FORBIDDEN_WORDS:
        assert word not in command, word


@pytest.mark.parametrize("module", [crashes, services, disk_memory])
def test_event_log_commands_cap_the_entries_and_look_back_once(module):
    assert "Get-WinEvent" not in module.COMMAND  # always through Read-Log
    assert "Read-Log @{" in module.COMMAND
    assert f"AddDays(-{LOOK_BACK_DAYS})" in module.COMMAND
    assert "-MaxEvents $n" in powershell.PREFIX


def test_every_query_has_an_entry_cap():
    assert f"Select-Object -First {devices.DEVICE_CAP} " in devices.COMMAND
    assert f"-First {disk_memory.DISK_CAP} " in disk_memory.COMMAND
    assert f"-First {disk_memory.VOLUME_CAP} " in disk_memory.COMMAND
    assert f"}} {disk_memory.LOW_MEMORY_CAP} |" in disk_memory.COMMAND
    assert f"}} {services.EVENT_CAP} |" in services.COMMAND
    assert f"}} {crashes.SYSTEM_EVENT_CAP} |" in crashes.COMMAND
    assert f"}} {crashes.APPLICATION_EVENT_CAP} |" in crashes.COMMAND


BACKSLASH = chr(92)


def test_devices_return_only_the_bus_prefix_of_the_instance_id():
    tail = BACKSLASH.join(["VID_0000&PID_0000", "EXAMPLE-SERIAL-123"])
    instance = BACKSLASH.join(["USB", tail])
    record = {
        "class": "Bluetooth",
        "name": "Example Adapter",
        "status": "Error",
        "problem": "CM_PROB_NONE",
        "bus": instance,
    }
    raw = json.dumps([record]).encode()
    result = devices.collect(runner=runner_of(raw))
    assert result.ok
    assert result.records[0]["bus"] == "USB"
    assert "EXAMPLE-SERIAL" not in str(result.records)
    assert BACKSLASH not in result.records[0]["bus"]


def test_devices_command_asks_for_the_bus_only():
    assert "InstanceId" in devices.COMMAND
    assert "bus=" in devices.COMMAND
    assert "-split" in devices.COMMAND  # cut at the first backslash


def test_devices_command_asks_for_the_manufacturer_and_still_the_name():
    # The name is still read: it is shown when hiding is off.
    assert "manufacturer=[string]$_.Manufacturer;" in devices.COMMAND
    assert "name=[string]$_.FriendlyName;" in devices.COMMAND


def test_devices_manufacturer_is_passed_through_as_read():
    record = {"class": "Net", "name": "Example", "manufacturer": "Intel"}
    result = devices.collect(runner=runner_of(json.dumps([record]).encode()))
    assert result.records[0]["manufacturer"] == "Intel"


def test_devices_bus_that_is_not_text_becomes_none():
    record = {"class": "Net", "name": "Example", "bus": 7}
    result = devices.collect(runner=runner_of(json.dumps([record]).encode()))
    assert result.records[0]["bus"] is None


def test_services_command_returns_the_first_two_properties_capped():
    command = services.COMMAND
    assert "props=" in command
    assert "Select-Object -First 2" in command
    assert "Properties[0]" not in command  # the rules pick the name


@pytest.mark.parametrize("module", [crashes, services])
def test_every_cut_inside_a_command_is_the_one_text_limit(module):
    # The copy inside each fixed command string is built from the owner.
    # PowerShell ignores case in type and method names, so the search
    # does too: a cut spelled [math]::min( is still found.
    cuts = re.findall(
        r"\[Math\]::Min\(\s*([^,]+?)\s*,", module.COMMAND, re.IGNORECASE
    )
    assert cuts == [str(MAX_TEXT_CHARS)]


def test_the_rules_cut_and_judge_names_by_the_same_limit():
    assert clean_text("x" * (MAX_TEXT_CHARS + 1)) == "x" * MAX_TEXT_CHARS
    assert not too_long_length(MAX_TEXT_CHARS)
    assert too_long_length(MAX_TEXT_CHARS + 1)


def test_services_command_asks_for_exactly_the_six_event_numbers():
    assert "Id=7000,7009,7023,7024,7031,7034;" in services.COMMAND


def test_crashes_command_returns_the_source_of_each_event():
    assert "provider=[string]$_.ProviderName" in crashes.COMMAND


def test_no_command_reads_the_message_text():
    for _, module in COLLECTORS:
        assert ".Message" not in module.COMMAND


def records_of(*logs):
    return json.dumps(
        [{"log": log, "id": 1, "time": "2026-11-10T00:00:00Z"} for log in logs]
    ).encode()


def test_review_9_system_and_application_events_have_separate_caps():
    # 200 newer application errors do not crowd out the one blue screen:
    # the System query is a query of its own.
    assert crashes.COMMAND.count("Read-Log @{") == 2
    assert crashes.APPLICATION_EVENT_CAP >= 200
    assert crashes.SYSTEM_EVENT_CAP >= 1


@pytest.mark.parametrize(
    "logs,incomplete",
    [
        (["System"] * 3 + ["Application"] * 3, False),
        (["System"] * crashes.SYSTEM_EVENT_CAP, True),
        (["Application"] * crashes.APPLICATION_EVENT_CAP, True),
    ],
)
def test_a_crashes_query_at_its_cap_is_marked_incomplete(logs, incomplete):
    result = crashes.collect(runner=runner_of(records_of(*logs)))
    assert result.ok and result.incomplete is incomplete


def test_other_queries_at_their_cap_are_marked_incomplete():
    many = json.dumps([{"name": "x"}] * devices.DEVICE_CAP).encode()
    assert devices.collect(runner=runner_of(many)).incomplete
    few = json.dumps([{"name": "x"}] * 3).encode()
    assert not devices.collect(runner=runner_of(few)).incomplete
    many = json.dumps([{"id": 7031}] * services.EVENT_CAP).encode()
    assert services.collect(runner=runner_of(many)).incomplete
    disks = json.dumps([{"kind": "disk"}] * disk_memory.DISK_CAP).encode()
    assert disk_memory.collect(runner=runner_of(disks)).incomplete
    one = json.dumps([{"kind": "disk"}]).encode()
    assert not disk_memory.collect(runner=runner_of(one)).incomplete


def test_the_commands_are_distinct():
    commands = {module.COMMAND for _, module in COLLECTORS}
    assert len(commands) == 4


def test_helper_prefix_is_read_only_setup():
    for word in FORBIDDEN_WORDS:
        assert word not in powershell.PREFIX, word


def test_devices_command_asks_for_the_numeric_problem_code():
    assert "code=[int]$_.ConfigManagerErrorCode" in devices.COMMAND


def collected_code(value):
    record = {"class": "Net", "name": "Example Adapter", "code": value}
    raw = json.dumps([record]).encode()
    return devices.collect(runner=runner_of(raw)).records[0]["code"]


def test_devices_keep_a_valid_problem_code_as_a_number():
    assert collected_code(28) == 28


def test_devices_treat_an_invalid_problem_code_as_no_code():
    for bad in (-1, 58, 10**12, 28.0, "28", True, None, [28], {"a": 1}):
        assert collected_code(bad) is None


def test_devices_treat_a_missing_problem_code_as_no_code():
    raw = json.dumps([{"class": "Net", "name": "Example Adapter"}]).encode()
    (record,) = devices.collect(runner=runner_of(raw)).records
    assert record["code"] is None
