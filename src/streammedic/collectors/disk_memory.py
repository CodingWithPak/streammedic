"""Disk health, free space and memory."""

from __future__ import annotations

from streammedic import powershell
from streammedic.lookback import LOOK_BACK_DAYS
from streammedic.powershell import PsResult, Runner

# The most disks and volumes read, and the most low-memory events.
DISK_CAP = 64
VOLUME_CAP = 64
LOW_MEMORY_CAP = 200
# The event the low-memory query asks for (Resource-Exhaustion-Detector).
LOW_MEMORY_EVENT = 2004
# The event-number lists in COMMAND, in the order they appear.
# ``tests/test_command_numbers.py`` holds the literal command text to them.
EVENT_QUERIES = ((LOW_MEMORY_EVENT,),)

# Read-only. Built once, at import, from the constants above; nothing
# read from Windows or typed by anyone is ever put into it.
COMMAND = (
    "$r=@(); "
    f"$r+=@(Get-PhysicalDisk | Select-Object -First {DISK_CAP} | "
    "ForEach-Object {[pscustomobject]@{kind='disk'; "
    "name=[string]$_.FriendlyName;health=[string]$_.HealthStatus; "
    "operational=[string]$_.OperationalStatus}}); "
    "$r+=@(Get-Volume | Where-Object {$_.DriveType -eq 'Fixed' -and "
    f"$_.DriveLetter}} | Select-Object -First {VOLUME_CAP} | "
    "ForEach-Object {[pscustomobject]@{kind='volume'; "
    "letter=[string]$_.DriveLetter;size=[int64]$_.Size; "
    "free=[int64]$_.SizeRemaining}}); "
    "$o=Get-CimInstance Win32_OperatingSystem; "
    "$r+=@([pscustomobject]@{kind='memory'; "
    "total_kb=[int64]$o.TotalVisibleMemorySize; "
    "free_kb=[int64]$o.FreePhysicalMemory}); "
    "$r+=@(Read-Log @{LogName='System'; "
    "ProviderName='Microsoft-Windows-Resource-Exhaustion-Detector';Id=2004; "
    f"StartTime=(Get-Date).AddDays(-{LOOK_BACK_DAYS})}} {LOW_MEMORY_CAP} | "
    "ForEach-Object {[pscustomobject]@{kind='lowmemory';"
    "time=$_.TimeCreated.ToString('o');id=[int]$_.Id}}); "
    "ConvertTo-Json -Compress -InputObject @($r)"
)
# The Windows modules COMMAND uses; nothing else is loaded (see
# ``powershell``). tests/test_module_lists.py checks this list.
MODULES = (
    "Microsoft.PowerShell.Utility",
    "Microsoft.PowerShell.Diagnostics",
    "CimCmdlets",
    "Storage",
)

# Seconds before the PowerShell child is ended.
TIMEOUT_SECONDS = 30

_CAPS = {"disk": DISK_CAP, "volume": VOLUME_CAP, "lowmemory": LOW_MEMORY_CAP}


def collect(runner: Runner | None = None) -> PsResult:
    """Ask Windows the one question and return plain records."""
    result = powershell.run_json(
        COMMAND, TIMEOUT_SECONDS, runner=runner, modules=MODULES
    )
    if not result.ok:
        return result
    counts: dict[str, int] = {}
    for record in result.records:
        if isinstance(record, dict) and isinstance(record.get("kind"), str):
            counts[record["kind"]] = counts.get(record["kind"], 0) + 1
    capped = any(counts.get(kind, 0) >= cap for kind, cap in _CAPS.items())
    return PsResult(ok=True, records=result.records, incomplete=capped)
