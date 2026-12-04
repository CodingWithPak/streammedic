"""Rules for the device-problems check.

A present device whose status is not "working" gets one finding, with
a plain meaning for the common problem codes.

Every finding's own text names a device by maker and kind only: its
sentences hold the tool's own words and the problem code, nothing else.
A dictionary from the collector also gives, apart, the findings that
name each device by its name and class (``Finding.named``), shown only
with hiding off. A ``SafeDevice`` from ``devicekind.generalize`` gives
no such findings: its name was never kept.
"""

from __future__ import annotations

import dataclasses

from streammedic import devicekind, devicetext
from streammedic.devicekind import Kind, SafeDevice
from streammedic.model import CheckResult, Finding, Severity
from streammedic.powershell import PsResult
from streammedic.rules._common import clean_text, whole_number

NAME = "Devices"
# Says only what the check established: a device the user disabled
# raises no warning, but is not said to be working.
OK_LINE = "No device driver problems found."

WORKING_STATUS = "ok"
DISABLED_CODE = 22
# The problem codes the findings show (0 is "no problem").
SHOWN_CODES = range(1, devicekind.PROBLEM_CODES.stop)
# What a device with no name is called when it is shown by name.
UNNAMED = "Device"

# Windows reports the problem as a name; each name has a number.
_CODE_BY_NAME = {
    "CM_PROB_NONE": 0,
    "CM_PROB_FAILED_START": 10,
    "CM_PROB_DISABLED": DISABLED_CODE,
    "CM_PROB_FAILED_INSTALL": 28,
    "CM_PROB_FAILED_ADD": 31,
    "CM_PROB_FAILED_POST_START": 43,
}

GENERAL_MEANING = (
    "Windows reports a problem with this device. It can misbehave or "
    "not work at all."
)
_MEANING_BY_CODE = {
    10: (
        "Windows could not start this device. Its driver is damaged "
        "or out of date, or the device itself is failing."
    ),
    28: (
        "Windows has no driver installed for this device, so the "
        "device cannot be used."
    ),
    31: (
        "Windows could not load the driver this device needs, so the "
        "device is not working."
    ),
    43: (
        "The device told Windows it had a problem, and Windows " "stopped it."
    ),
}

_REPAIR_STEP = (
    "If a new driver does not help, the part itself can be faulty. "
    "Take the PC to a repair shop to test it."
)


def _problem_code(value: object) -> int | None:
    """Turn a problem name or number into its code, if it has one."""
    number = whole_number(value)
    if number is not None:
        return number
    if isinstance(value, str):
        text = value.strip()
        if text.isdecimal():
            return int(text)
        return _CODE_BY_NAME.get(text.upper())
    return None


def _unidentified(name: str) -> bool:
    """True for the name given to a device that has none."""
    return name.strip().lower() == UNNAMED.lower()


def _steps(bluetooth: bool, code: int | None):
    # The device is named in the title, not here: a name followed by
    # more words could set off a label in the hiding.
    driver = (
        "Download the newest driver for this device from the maker's "
        "website and install it. For a part built into the PC, use the "
        "PC maker's support page."
    )
    steps = []
    if bluetooth:
        steps.append(
            "Check that Bluetooth is switched on in Windows settings."
        )
    if code == 43:
        steps.append(
            "If it is a plug-in device, unplug it and plug it back in."
        )
    if code != 28:
        steps.append("Restart the PC, then check this device again.")
    steps.append(driver)
    if code == 28 or code is None:
        steps.append("Restart the PC after the driver is installed.")
    else:
        steps.append(
            "If it still fails, install the same driver again over the "
            "existing one, then restart."
        )
    steps.append(_REPAIR_STEP)
    return tuple(steps)


def _problem_found(code: int | None) -> str:
    if code:
        return f"Windows reports a problem (problem code {code})"
    return "Windows reports a problem"


def _named_finding(
    name: str, device_class: str | None, code: int | None, count: int = 1
) -> Finding:
    """A finding that names the device (hiding off)."""
    unknown = _unidentified(name)
    # A name or class taken from Windows comes last or before a comma,
    # never straight before a space, a quote or a bracket.
    found = _problem_found(code)
    if unknown and count > 1:
        found += f" with {count} unidentified devices"
    elif unknown:
        found += " with an unidentified device"
    elif count > 1:
        found += f" with {count} devices"
    else:
        found += " with a device"
    if device_class:
        found += f" of type {device_class}"
    if not unknown:
        comma = "," if device_class or count > 1 else ""
        each = "each " if count > 1 else ""
        found += f"{comma} {each}called {name}"
    if not unknown:
        title = f"A device has a driver problem: {name}"
    elif code == 28:
        title = "An unidentified device has no driver installed"
    else:
        title = "An unidentified device has a driver problem"
    bluetooth = bool(device_class) and device_class.lower() == "bluetooth"
    return Finding(
        severity=Severity.WARN,
        title=title,
        found=found + ".",
        means=_MEANING_BY_CODE.get(code, GENERAL_MEANING),
        do=_steps(bluetooth, code),
    )


def _safe_finding(
    kind: Kind, maker: str | None, code: int | None, count: int = 1
) -> Finding:
    """A finding by maker and kind only (hiding on): table words only."""
    device = devicetext.phrase(kind, maker, count)
    verb = "has" if count == 1 else "have"
    problem = "no driver installed" if code == 28 else "a driver problem"
    return Finding(
        severity=Severity.WARN,
        title=f"{device[0].upper()}{device[1:]} {verb} {problem}",
        found=f"{_problem_found(code)} with {device}.",
        means=_MEANING_BY_CODE.get(code, GENERAL_MEANING),
        do=_steps(kind.bluetooth, code),
    )


def _device_code(problem_value, code_value) -> int | None:
    """The device's problem code, or None when Windows cannot give it.

    The checked number comes first, then the problem field. Only a code
    Windows can give is kept, so the number cannot carry anything else.
    """
    code = whole_number(code_value)
    if code not in SHOWN_CODES:
        code = _problem_code(problem_value)
    return code if code in SHOWN_CODES else None


def _failing_code(status_value, problem_value, code_value=None):
    """(True, code) for a device to report, (False, None) to skip it."""
    status = clean_text(status_value)
    code = _device_code(problem_value, code_value)
    if status is not None and status.lower() == WORKING_STATUS:
        return False, None
    if status is None and not code:
        return False, None
    if code == DISABLED_CODE:
        return False, None
    return True, code


def _safe_key(safe: SafeDevice) -> tuple | None:
    """The key a failing device is counted under by maker and kind."""
    failing, code = _failing_code(safe.status, safe.problem, safe.code)
    if not failing:
        return None
    return (safe.kind, safe.maker, code)


def _named_key(record: dict) -> tuple:
    """The key a failing device is counted under by its own name."""
    _failing, code = _failing_code(
        record.get("status"), record.get("problem"), record.get("code")
    )
    # A device with no name is still worth a finding: its status and
    # problem code say what is wrong, so it is "unidentified".
    name = clean_text(record.get("name")) or UNNAMED
    return (name, clean_text(record.get("class")), code)


def evaluate(collected: PsResult) -> CheckResult:
    """Turn the devices collector's result into findings.

    Each finding's own text is built from the tables only. For records
    from the collector it also carries, as ``named``, the findings that
    name each device; a view shows those only with hiding off. Devices
    whose texts read word for word the same are one finding with a
    count.
    """
    if not collected.ok:
        return CheckResult.could_not_check(NAME, collected.reason)
    groups: dict[tuple, dict[tuple, int]] = {}
    counts: dict[tuple, int] = {}
    for record in collected.records:
        if isinstance(record, SafeDevice):
            safe, named = record, None
        elif isinstance(record, dict):
            safe, named = devicekind.safe_device(record), _named_key(record)
        else:
            continue
        key = _safe_key(safe)
        if key is None:
            continue
        counts[key] = counts.get(key, 0) + 1
        names = groups.setdefault(key, {})
        if named is not None:
            names[named] = names.get(named, 0) + 1
    findings = [
        dataclasses.replace(
            _safe_finding(*key, counts[key]),
            named=tuple(
                _named_finding(*named, count)
                for named, count in groups[key].items()
            ),
        )
        for key in counts
    ]
    return CheckResult.from_findings(NAME, findings, OK_LINE)
