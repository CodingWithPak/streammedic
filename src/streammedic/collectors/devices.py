"""Devices with driver problems."""

from __future__ import annotations

from streammedic import powershell
from streammedic.devicekind import PROBLEM_CODES
from streammedic.powershell import PsResult, Runner

# The most devices the query returns.
DEVICE_CAP = 200

# Read-only. Built once, at import, from the constant above; nothing
# read from Windows or typed by anyone is ever put into it.
COMMAND = (
    "ConvertTo-Json -Compress -InputObject @( "
    "Get-PnpDevice -PresentOnly | Where-Object {$_.Status -ne 'OK'} | "
    f"Select-Object -First {DEVICE_CAP} | ForEach-Object {{ "
    "[pscustomobject]@{class=[string]$_.Class;name=[string]$_.FriendlyName; "
    "manufacturer=[string]$_.Manufacturer; "
    "status=[string]$_.Status;problem=[string]$_.Problem; "
    "code=[int]$_.ConfigManagerErrorCode; "
    # Only the text before the first backslash of the instance id (the
    # bus, such as USB or PCI). The rest identifies the machine.
    "bus=[string]($_.InstanceId -split '\\\\')[0]} })"
)
# The Windows modules COMMAND uses; nothing else is loaded (see
# ``powershell``). tests/test_module_lists.py checks this list.
MODULES = ("Microsoft.PowerShell.Utility", "PnpDevice")

# Seconds before the PowerShell child is ended.
TIMEOUT_SECONDS = 30


def _bus_only(value: object) -> str | None:
    """The text before the first backslash; nothing after it is kept."""
    if not isinstance(value, str):
        return None
    return value.split(chr(92), 1)[0].strip() or None


def _problem_code(value: object) -> int | None:
    """The numeric problem code, if it is a whole number Windows gives."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value in PROBLEM_CODES else None
    return None


def collect(runner: Runner | None = None) -> PsResult:
    """Ask Windows the one question and return plain records.

    Each record carries ``bus`` only: the instance id up to its first
    backslash. This is enforced here as well as in the command. Each
    also carries ``code``: Windows' numeric problem code, or None when
    it is missing or not a valid code.
    """
    result = powershell.run_json(
        COMMAND, TIMEOUT_SECONDS, runner=runner, modules=MODULES
    )
    if not result.ok:
        return result
    records = [
        (
            {
                **record,
                "bus": _bus_only(record.get("bus")),
                "code": _problem_code(record.get("code")),
            }
            if isinstance(record, dict)
            else record
        )
        for record in result.records
    ]
    return PsResult(
        ok=True, records=records, incomplete=len(records) >= DEVICE_CAP
    )
