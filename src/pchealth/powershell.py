"""Run one fixed, read-only PowerShell command and return parsed JSON.

Every command passed in is a module-level constant of a collector. The
helper never builds a command from data: it wraps it in one fixed
prefix and one fixed error handler and runs the result through Windows
PowerShell with no profile and no prompts. A failure of any kind comes
back as a "could not check" result with a short reason; nothing here
raises to the caller.

Errors stop the command: an error that PowerShell would otherwise only
report and carry on past (access denied, a missing log) ends the run
with an exit code, so a refused query can never read as an empty,
healthy answer. "No events found" from the event log is not an error:
``Read-Log`` turns it into an empty list.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pchealth.children import ChildOwner, ProcessOutput

__all__ = [
    "PsResult",
    "ProcessOutput",
    "Runner",
    "cancellable_runner",
    "could_not_check",
    "parse_records",
    "run_json",
    "run_process",
]

# Fixed setup run before every command: UTF-8 output, every error stops
# the command, no progress bars. ``Read-Log $filter $cap`` reads at most
# ``$cap`` events and returns nothing when the log simply has none.
PREFIX = (
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
    "$ErrorActionPreference='Stop';"
    "$ProgressPreference='SilentlyContinue';"
    "function Read-Log($f,$n){try{"
    "@(Get-WinEvent -FilterHashtable $f -MaxEvents $n -ErrorAction Stop)"
    "}catch{if($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*')"
    "{throw}}};"
)

# Exit codes the fixed error handler uses.
ACCESS_DENIED_EXIT = 5
QUERY_FAILED_EXIT = 4

# Fixed error handler: access refused gives one code, any other error
# another. Nothing about the error is written out.
HANDLER = (
    "$d=$_.CategoryInfo.Category -eq 'PermissionDenied';$e=$_.Exception;"
    "while($e){if($e -is [System.UnauthorizedAccessException]){$d=$true};"
    "$e=$e.InnerException};"
    f"if($d){{exit {ACCESS_DENIED_EXIT}}};exit {QUERY_FAILED_EXIT}"
)

ACCESS_DENIED = "Windows refused access to this information for a normal user"
QUERY_FAILED = "Windows reported an error while reading this information"
# The reason a check gives when the scan was cancelled while it ran.
CANCELLED = "The scan was cancelled"

_RELATIVE_PATH = Path("WindowsPowerShell") / "v1.0"
_EXECUTABLE = "powershell.exe"
# A drive letter, a colon and a back slash: the only system folder used.
_DRIVE_PATH = re.compile(r"^[A-Za-z]:\\")
_MAX_PATH = 260


@dataclass(frozen=True)
class PsResult:
    """Plain records, or a "could not check" with the reason why."""

    ok: bool
    records: list[dict] = field(default_factory=list)
    reason: str = ""
    # True when a query reached its entry limit, so there may be more.
    incomplete: bool = False


Runner = Callable[[list[str], float], ProcessOutput]


def could_not_check(reason: str) -> PsResult:
    """Return the "could not check" value for ``reason``."""
    return PsResult(ok=False, records=[], reason=reason)


def script_for(command: str) -> str:
    """The full script run for the constant ``command``."""
    return PREFIX + "try{" + command + "}catch{" + HANDLER + "}"


def windows_system_folder() -> str | None:
    """The system folder, as Windows itself reports it, or None.

    ``GetSystemDirectoryW`` reads it from Windows, not from an
    environment variable that a user or a parent process can set, and
    does no input or output on any disk.
    """
    if os.name != "nt":
        return None
    import ctypes

    buffer = ctypes.create_unicode_buffer(_MAX_PATH)
    length = ctypes.windll.kernel32.GetSystemDirectoryW(buffer, _MAX_PATH)
    if length <= 0 or length >= _MAX_PATH:
        return None
    return buffer.value


# Looked up through the module, so tests can stand in for Windows.
system_folder = windows_system_folder


def powershell_path() -> Path | None:
    """Windows PowerShell under the system folder Windows reports, or None.

    Only a folder on a drive letter is used; anything else gives None.
    """
    folder = system_folder()
    if not folder or not _DRIVE_PATH.match(folder):
        return None
    return Path(folder) / _RELATIVE_PATH / _EXECUTABLE


def run_process(args: list[str], timeout: float) -> ProcessOutput:
    """Run ``args`` with a time and an output limit, owned to the end."""
    return ChildOwner().run(args, timeout)


def cancellable_runner(should_stop: Callable[[], bool]) -> Runner:
    """Make a runner that ends its child as soon as ``should_stop()``.

    It also ends the child at the time limit. If the signal is already
    set, no child is started.
    """
    return ChildOwner(should_stop).run


def parse_records(stdout: bytes) -> PsResult:
    """Turn PowerShell's JSON output into a list of plain records."""
    text = stdout.decode("utf-8-sig", errors="replace").strip()
    if not text:
        return could_not_check("PowerShell returned no output")
    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001 - any parse failure, even too deep
        return could_not_check("PowerShell output was not valid JSON")
    if isinstance(data, dict):
        return could_not_check(
            "PowerShell returned a single object, not a list"
        )
    if not isinstance(data, list):
        return could_not_check("PowerShell output was not a list")
    if not all(isinstance(item, dict) for item in data):
        return could_not_check("PowerShell list held something unexpected")
    return PsResult(ok=True, records=data)


def run_json(
    command: str, timeout: float, runner: Runner | None = None
) -> PsResult:
    """Run the constant ``command`` and return its parsed records."""
    exe = powershell_path()
    # The path comes from Windows itself, never from the environment, so
    # this is the only file-system call made before PowerShell starts.
    if exe is None or not exe.is_file():
        return could_not_check("Windows PowerShell was not found")
    args = [
        str(exe),
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        script_for(command),
    ]
    try:
        output = (runner or run_process)(args, timeout)
    except Exception:  # noqa: BLE001 - any failure is "could not check"
        return could_not_check("PowerShell could not be started")
    if output.cancelled:
        return could_not_check(CANCELLED)
    if output.too_large:
        return could_not_check(
            "PowerShell returned more output than this check reads"
        )
    if output.timed_out:
        return could_not_check(
            f"PowerShell passed its time limit of {timeout:g} seconds"
        )
    if output.exit_code == ACCESS_DENIED_EXIT:
        return could_not_check(ACCESS_DENIED)
    if output.exit_code == QUERY_FAILED_EXIT:
        return could_not_check(QUERY_FAILED)
    if output.exit_code != 0:
        return could_not_check(
            f"PowerShell exited with code {output.exit_code}"
        )
    return parse_records(output.stdout)
