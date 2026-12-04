"""The answer key: the owner's known problems, with invented records.

Eleven failures of "Windows Audio" over 30 days and one present
Bluetooth adapter with problem code 31 must each become one finding.
"""

import re

from builders import all_texts, device, ok, service_failure

from streammedic.model import Severity, Status
from streammedic.rules import crashes, devices, disk_memory, services

DAYS = [2, 3, 5, 7, 8, 10, 12, 14, 15, 17, 18]


def audio_records():
    return [service_failure("Windows Audio", day=d) for d in DAYS]


def adapter_records():
    return [
        device(
            "Example Bluetooth Adapter",
            "Bluetooth",
            "Error",
            "CM_PROB_FAILED_ADD",
            "USB",
        )
    ]


def test_answer_key():
    result = services.evaluate(ok(audio_records()))
    assert result.status is Status.BAD
    (item,) = result.findings
    assert item.severity is Severity.BAD
    assert "Windows Audio" in item.title
    assert "11 times" in item.found
    assert "Nov 18, 2026" in item.found

    result = devices.evaluate(ok(adapter_records()))
    assert result.status is Status.WARN
    (safe,) = result.findings
    assert safe.title == "A Bluetooth adapter has a driver problem"
    (item,) = result.shown(hidden=False).findings
    assert item.severity is Severity.WARN
    assert "Example Bluetooth Adapter" in item.title
    assert "problem code 31" in item.found


def test_every_text_is_plain_and_every_step_is_safe():
    results = [
        services.evaluate(ok(audio_records())),
        devices.evaluate(ok(adapter_records())),
    ]
    forbidden_steps = re.compile(
        r"delete|erase|wipe|registry|regedit|administrator|"
        r"disable|turn off|antivirus|firewall|powershell|"
        r"command prompt|cmd|sfc|format",
        re.IGNORECASE,
    )
    for result in results:
        for item in result.findings:
            assert 1 <= len(item.do) <= 6
            assert item.title and "\n" not in item.title
            for step in item.do:
                assert not forbidden_steps.search(step), step
        for text in all_texts(result):
            assert not re.search(r"\b7\d{3}\b|CM_PROB|0x|Event ID", text)


def test_modules_keep_their_check_names():
    names = {
        crashes.NAME: "Crashes",
        services.NAME: "Services",
        devices.NAME: "Devices",
        disk_memory.NAME: "Disk and memory",
    }
    assert all(key == value for key, value in names.items())
