"""Crashes: blue screens, unexpected shutdowns, application crashes.

Critical System events and application events are two queries with a
limit each, so a busy Application log can never push a blue screen out
of the answer. When either query reaches its limit, the result is
marked as possibly incomplete.

For application events the program is read from one structured
property, its path, which does not depend on the language Windows is
shown in. The message text is not read at all.
"""

from __future__ import annotations

from streammedic import powershell
from streammedic.lookback import LOOK_BACK_DAYS
from streammedic.powershell import PsResult, Runner
from streammedic.textlimit import MAX_TEXT_CHARS

SYSTEM_LOG = "System"
APPLICATION_LOG = "Application"
# The most events each query reads.
SYSTEM_EVENT_CAP = 200
APPLICATION_EVENT_CAP = 500
# The property that holds the program's path, by event number:
# Application Error (1000) and Application Hang (1002).
APP_CRASH_EVENT = 1000
APP_HANG_EVENT = 1002
APP_PATH_PROPERTY = {APP_CRASH_EVENT: 10, APP_HANG_EVENT: 5}
# The System events: an unexpected shutdown (Kernel-Power), a blue
# screen (bugcheck report) and an unexpected shutdown noted at the next
# start (EventLog). The rules import these numbers.
KERNEL_POWER_EVENT = 41
BLUE_SCREEN_EVENT = 1001
DIRTY_SHUTDOWN_EVENT = 6008
SYSTEM_EVENT_IDS = (
    KERNEL_POWER_EVENT,
    BLUE_SCREEN_EVENT,
    DIRTY_SHUTDOWN_EVENT,
)
APPLICATION_EVENT_IDS = tuple(APP_PATH_PROPERTY)
# The event-number lists in COMMAND, in the order they appear.
# ``tests/test_command_numbers.py`` holds the literal command text to them.
EVENT_QUERIES = (SYSTEM_EVENT_IDS, APPLICATION_EVENT_IDS)

# The path is made into one value: ASCII spaces and tabs trimmed from
# both ends, only the letters A to Z put in lower case (Windows names
# ignore case; no other character is folded, so a look-alike letter
# stays a different name). Everything returned comes from that value:
# the file name after the last slash (``app``, cut to MAX_TEXT_CHARS), its
# full length (``app_len``, so a cut name is never taken for a listed
# one), the SHA-256 digest of the whole file name (``app_id``, the one
# identity the rules tally by, never shown), and whether the folder
# before it is Windows' own (``system``: $null when there is no folder).
# The folder is compared ordinally with the Windows folder and its
# system folders, which come from Windows and get the same treatment.
# Nothing is looked up; the path itself never leaves.
_PATH_INDEX = ";".join(f"{i}={p}" for i, p in APP_PATH_PROPERTY.items())
_APP_IDS = ",".join(str(i) for i in APP_PATH_PROPERTY)

# Read-only. Built once, at import, from the constants above; nothing
# read from Windows or typed by anyone is ever put into it.
COMMAND = (
    f"$s=(Get-Date).AddDays(-{LOOK_BACK_DAYS}); $r=@(); "
    "$h=[Security.Cryptography.SHA256]::Create(); "
    "$m={param($t) [regex]::Replace(([string]$t).Trim([char[]]@(32,9)),"
    "'[A-Z]',{$args[0].Value.ToLowerInvariant()})}; "
    "$y=[Environment]::SystemDirectory; $o=[IO.Path]::GetDirectoryName($y); "
    '$z=[string[]]@($o,$y,"$o\\SysWOW64" | ForEach-Object {& $m $_}); '
    f"$r+=@(Read-Log @{{LogName='{SYSTEM_LOG}';Id=41,1001,6008;"
    f"StartTime=$s}} {SYSTEM_EVENT_CAP} | ForEach-Object {{ "
    "[pscustomobject]@{time=$_.TimeCreated.ToString('o');"
    f"log='{SYSTEM_LOG}';id=[int]$_.Id;"
    "provider=[string]$_.ProviderName} }); "
    f"$r+=@(Read-Log @{{LogName='{APPLICATION_LOG}';Id={_APP_IDS};"
    f"StartTime=$s}} {APPLICATION_EVENT_CAP} | ForEach-Object {{ "
    f"$i=@{{{_PATH_INDEX}}}[[int]$_.Id]; $v=& $m ($_.Properties[$i].Value); "
    "$k=$v.LastIndexOfAny([char[]]@(92,47)); $n=$v.Substring($k+1); $w=$null; "
    "if ($k -ge 0) {$w=[Array]::IndexOf($z,$v.Substring(0,$k)) -ge 0}; "
    "[pscustomobject]@{time=$_.TimeCreated.ToString('o');"
    f"log='{APPLICATION_LOG}';id=[int]$_.Id;"
    "provider=[string]$_.ProviderName;system=$w;"
    f"app=$n.Substring(0,[Math]::Min({MAX_TEXT_CHARS},$n.Length));"
    "app_len=$n.Length;"
    "app_id=-join ($h.ComputeHash([Text.Encoding]::UTF8.GetBytes($n)) | "
    "ForEach-Object {$_.ToString('x2')})} }); "
    "ConvertTo-Json -Compress -InputObject @($r)"
)
# The Windows modules COMMAND uses; nothing else is loaded (see
# ``powershell``). tests/test_module_lists.py checks this list.
MODULES = ("Microsoft.PowerShell.Utility", "Microsoft.PowerShell.Diagnostics")

# Seconds before the PowerShell child is ended.
TIMEOUT_SECONDS = 30


def _count(records: list, log: str) -> int:
    return sum(
        1
        for record in records
        if isinstance(record, dict) and record.get("log") == log
    )


def collect(runner: Runner | None = None) -> PsResult:
    """Ask Windows the two questions and return plain records."""
    result = powershell.run_json(
        COMMAND, TIMEOUT_SECONDS, runner=runner, modules=MODULES
    )
    if not result.ok:
        return result
    capped = (
        _count(result.records, SYSTEM_LOG) >= SYSTEM_EVENT_CAP
        or _count(result.records, APPLICATION_LOG) >= APPLICATION_EVENT_CAP
    )
    return PsResult(ok=True, records=result.records, incomplete=capped)
