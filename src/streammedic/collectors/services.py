"""Services that keep stopping.

Each record carries the event's first two properties as text. Which of
them is the service name depends on the event number, and the rules
decide that, so it can be tested without Windows. The message text is
not read.
"""

from __future__ import annotations

from streammedic import powershell
from streammedic.lookback import LOOK_BACK_DAYS
from streammedic.powershell import PsResult, Runner
from streammedic.textlimit import MAX_TEXT_CHARS

# The most events the query reads.
EVENT_CAP = 200
# Which property of each event holds the service name (0 is the first).
# Most events start with the name; 7009 starts with the timeout in
# milliseconds ("A timeout was reached (%1 milliseconds) while waiting
# for the %2 service to connect"), so its name is the second property.
# The keys are the one definition of the event numbers the command asks
# for; the rules import both. ``tests/test_command_numbers.py`` holds the
# literal command text to them.
NAME_POSITION = {
    7000: 0,
    7009: 1,
    7023: 0,
    7024: 0,
    7031: 0,
    7034: 0,
}
EVENT_IDS = tuple(NAME_POSITION)
# How many properties of each event the command returns.
PROPERTY_COUNT = 2
# A service that times out logs 7009 for the timeout and then 7000 for
# the failed start (see the rules).
START_TIMEOUT_EVENT = 7009
START_FAILED_EVENT = 7000
# "The service terminated unexpectedly" (7031 with a recovery action
# configured, 7034 without one).
UNEXPECTED_STOP_EVENTS = (7031, 7034)
# "The service terminated with the following error": 7023 gives a
# Windows error, 7024 an error code of the service's own. Either code is
# the second property, written as an insertion string such as ``%%50``.
ERROR_STOP_EVENT = 7023
SERVICE_ERROR_STOP_EVENT = 7024
ERROR_POSITION = 1
# The event-number lists in COMMAND, in the order they appear.
EVENT_QUERIES = (EVENT_IDS,)
# Each property is returned cut to MAX_TEXT_CHARS characters. The full
# length of each is returned too (``lens``), so a name that was cut is
# never taken for a listed one, and the SHA-256 digest of each whole
# property with only the letters A to Z put in lower case (``ids``): the
# one identity the rules tally by. Only ASCII spaces and tabs are
# trimmed from the ends first (a non-breaking space is part of the
# name); no other character is folded. The digest is never shown.

# Read-only. Built once, at import, from the constants above; nothing
# read from Windows or typed by anyone is ever put into it.
COMMAND = (
    f"$s=(Get-Date).AddDays(-{LOOK_BACK_DAYS}); "
    "$h=[Security.Cryptography.SHA256]::Create(); "
    "ConvertTo-Json -Compress -InputObject @( "
    "Read-Log @{LogName='System';"
    "ProviderName='Service Control Manager';"
    f"Id=7000,7009,7023,7024,7031,7034;StartTime=$s}} {EVENT_CAP} | "
    "ForEach-Object {"
    "$v=@($_.Properties | Select-Object -First 2 | "
    "ForEach-Object {([string]$_.Value).Trim([char[]]@(32,9))}); "
    "[pscustomobject]@{time=$_.TimeCreated.ToString('o');"
    "id=[int]$_.Id; "
    "props=@($v | ForEach-Object {$_.Substring(0,"
    f"[Math]::Min({MAX_TEXT_CHARS},$_.Length))}}); "
    "lens=@($v | ForEach-Object {$_.Length}); "
    "ids=@($v | ForEach-Object {-join ($h.ComputeHash("
    "[Text.Encoding]::UTF8.GetBytes([regex]::Replace($_,'[A-Z]',"
    "{$args[0].Value.ToLowerInvariant()}))) | "
    "ForEach-Object {$_.ToString('x2')})})} })"
)
# The Windows modules COMMAND uses; nothing else is loaded (see
# ``powershell``). tests/test_module_lists.py checks this list.
MODULES = ("Microsoft.PowerShell.Utility", "Microsoft.PowerShell.Diagnostics")

# Seconds before the PowerShell child is ended.
TIMEOUT_SECONDS = 30


def collect(runner: Runner | None = None) -> PsResult:
    """Ask Windows the one question and return plain records."""
    result = powershell.run_json(
        COMMAND, TIMEOUT_SECONDS, runner=runner, modules=MODULES
    )
    if not result.ok:
        return result
    return PsResult(
        ok=True,
        records=result.records,
        incomplete=len(result.records) >= EVENT_CAP,
    )
