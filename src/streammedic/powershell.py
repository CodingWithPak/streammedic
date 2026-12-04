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

Module auto-loading is off. Each command names the Windows modules it
needs, and only those are imported, each by its full path in the modules
folder of PowerShell's own home (``$PSHOME``). No module folder is
searched for a command: a module installed elsewhere can neither stand in
for a Windows command nor make PowerShell analyse every installed module
first, which took over 20 seconds in each process on a machine with many
large modules. A command that needs a module it did not name fails with
"command not found", which ends as "could not check".

PowerShell gets an environment made for it: the parent's copy without
any setting that tells PowerShell where to look for modules or write its
module cache, and a module path holding only the modules folder of the
PowerShell home that Windows reports. A module folder on a share, set by
a work PC's policy or a user, is never searched during a scan. The
settings that name the Windows folder (``windir`` and ``SystemRoot``),
which Windows' own module manifests build paths from, are set from the
Windows folder that Windows reports, never passed on from the parent.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from streammedic.children import ChildOwner, ProcessOutput

__all__ = [
    "PsResult",
    "ProcessOutput",
    "Runner",
    "cancellable_runner",
    "import_lines",
    "could_not_check",
    "parse_records",
    "run_json",
    "run_process",
]

# Fixed setup run before every command: UTF-8 output, every error stops
# the command, no progress bars, no module loaded unless the command
# imports it. ``Read-Log $filter $cap`` reads at most
# ``$cap`` events and returns nothing when the log simply has none.
PREFIX = (
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
    "$ErrorActionPreference='Stop';"
    "$ProgressPreference='SilentlyContinue';"
    "$PSModuleAutoLoadingPreference='None';"
    "function Read-Log($f,$n){try{"
    "@(Get-WinEvent -FilterHashtable $f -MaxEvents $n -ErrorAction Stop)"
    "}catch{if($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*')"
    "{throw}}};"
)

# Exit codes the fixed error handler uses.
ACCESS_DENIED_EXIT = 5
QUERY_FAILED_EXIT = 4
MISSING_COMMAND_EXIT = 6
MISSING_MODULE_EXIT = 7

# Fixed error handler: access refused gives one code, a module that is
# not on the PC another, a command that PowerShell could not find a
# third, any other error a fourth. Nothing about the error is written
# out.
HANDLER = (
    "$d=$_.CategoryInfo.Category -eq 'PermissionDenied';$c=$false;"
    "$m=$_.FullyQualifiedErrorId -like 'Modules_ModuleNotFound,*';"
    "$e=$_.Exception;"
    "while($e){if($e -is [System.UnauthorizedAccessException]){$d=$true};"
    "if($e -is [System.Management.Automation.CommandNotFoundException])"
    "{$c=$true};$e=$e.InnerException};"
    f"if($d){{exit {ACCESS_DENIED_EXIT}}};"
    f"if($m){{exit {MISSING_MODULE_EXIT}}};"
    f"if($c){{exit {MISSING_COMMAND_EXIT}}};exit {QUERY_FAILED_EXIT}"
)

ACCESS_DENIED = "Windows refused access to this information for a normal user"
QUERY_FAILED = "Windows reported an error while reading this information"
MISSING_COMMAND = "PowerShell could not find a command this check needs"
# A module the command imports is not on this PC: the import failed
# before any question was asked.
MISSING_MODULE = "PowerShell could not find a Windows module this check needs"
BAD_MODULE_NAME = "A module this check names is not a plain module name"
# The reason a check gives when the scan was cancelled while it ran.
CANCELLED = "The scan was cancelled"

_RELATIVE_PATH = Path("WindowsPowerShell") / "v1.0"
_EXECUTABLE = "powershell.exe"
_MODULES = "Modules"
# A module is named by its folder under ``$PSHOME\Modules``: letters and
# digits in parts joined by dots, nothing that could leave that folder.
_MODULE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z0-9]+)*")
# Settings that steer where PowerShell looks for modules or writes its
# module cache. The child never gets the parent's value of either; the
# names are compared in capitals, as Windows ignores case in them. The
# cache is not pointed at NUL: measured, that made the scan about 2.7
# seconds slower.
_MODULE_SETTINGS = ("PSMODULEPATH", "PSMODULEANALYSISCACHEPATH")
# The settings that name the Windows folder. The child gets each one, in
# this spelling, from the folder Windows reports and never the parent's
# value in any letter case; without that folder it gets neither. Windows'
# Storage manifest builds the path of a file it loads from ``windir``.
WINDOWS_FOLDER_SETTINGS = ("SystemRoot", "windir")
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


# A runner takes the command line, the time limit and, by name, the
# child's environment (``env``).
Runner = Callable[..., ProcessOutput]


def could_not_check(reason: str) -> PsResult:
    """Return the "could not check" value for ``reason``."""
    return PsResult(ok=False, records=[], reason=reason)


def import_lines(modules: Sequence[str]) -> str:
    """The import of each module in ``modules``, in order.

    Each module is imported by its full path in the modules folder of
    PowerShell's own home, so no module path is searched. A name that is
    not a plain module name raises ``ValueError``.
    """
    for name in modules:
        if not (isinstance(name, str) and _MODULE_NAME.fullmatch(name)):
            raise ValueError(f"not a plain module name: {name!r}")
    return "".join(
        f"Import-Module -Name ($PSHOME+'\\{_MODULES}\\{name}');"
        for name in modules
    )


def script_for(command: str, modules: Sequence[str]) -> str:
    """The full script run for the constant ``command``.

    ``modules`` are the Windows modules the command needs; they are
    imported inside the error handler, so a failed import is "could not
    check" like any other error.
    """
    return (
        PREFIX
        + "try{"
        + import_lines(modules)
        + command
        + "}catch{"
        + HANDLER
        + "}"
    )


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


def windows_windows_folder() -> str | None:
    """The Windows folder, as Windows itself reports it, or None.

    ``GetSystemWindowsDirectoryW`` gives the shared Windows folder (not a
    per-user one on a terminal server), from Windows, not from an
    environment variable. Only a folder on a drive letter is returned.
    """
    if os.name != "nt":
        return None
    import ctypes

    buffer = ctypes.create_unicode_buffer(_MAX_PATH)
    kernel32 = ctypes.windll.kernel32
    length = kernel32.GetSystemWindowsDirectoryW(buffer, _MAX_PATH)
    if length <= 0 or length >= _MAX_PATH:
        return None
    if not _DRIVE_PATH.match(buffer.value):
        return None
    return buffer.value


# Looked up through the module, so tests can stand in for Windows.
windows_folder = windows_windows_folder


def powershell_home() -> Path | None:
    """The Windows PowerShell folder under the system folder, or None.

    Only a system folder on a drive letter is used; anything else gives
    None.
    """
    folder = system_folder()
    if not folder or not _DRIVE_PATH.match(folder):
        return None
    return Path(folder) / _RELATIVE_PATH


def powershell_path() -> Path | None:
    """Windows PowerShell under the system folder Windows reports, or None."""
    home = powershell_home()
    return None if home is None else home / _EXECUTABLE


def child_environment(
    home: Path, parent: Mapping[str, str] | None = None
) -> dict[str, str]:
    """The environment PowerShell from ``home`` is started with.

    A copy of ``parent`` (this process's environment by default) without
    the module settings and the Windows folder settings, a module path of
    ``home``'s modules folder only, and the Windows folder settings from
    the folder Windows reports. Windows PowerShell itself adds the
    Program Files modules folder, which Windows reports, not the
    environment.
    """
    source = os.environ if parent is None else parent
    dropped = {
        *_MODULE_SETTINGS,
        *(n.upper() for n in WINDOWS_FOLDER_SETTINGS),
    }
    env = {
        name: value
        for name, value in source.items()
        if name.upper() not in dropped
    }
    env["PSModulePath"] = str(home / _MODULES)
    folder = windows_folder()
    if folder:
        for name in WINDOWS_FOLDER_SETTINGS:
            env[name] = folder
    return env


def run_process(
    args: list[str], timeout: float, env: Mapping[str, str] | None = None
) -> ProcessOutput:
    """Run ``args`` with a time and an output limit, owned to the end.

    ``env`` is the child's environment; None passes this process's on.
    """
    return ChildOwner().run(args, timeout, env=env)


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
    command: str,
    timeout: float,
    runner: Runner | None = None,
    *,
    modules: Sequence[str],
) -> PsResult:
    """Run the constant ``command`` and return its parsed records.

    ``modules`` names every Windows module the command uses; nothing
    else is loaded.
    """
    try:
        script = script_for(command, modules)
    except ValueError:
        return could_not_check(BAD_MODULE_NAME)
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
        script,
    ]
    try:
        output = (runner or run_process)(
            args, timeout, env=child_environment(exe.parent)
        )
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
    if output.exit_code == MISSING_COMMAND_EXIT:
        return could_not_check(MISSING_COMMAND)
    if output.exit_code == MISSING_MODULE_EXIT:
        return could_not_check(MISSING_MODULE)
    if output.exit_code != 0:
        return could_not_check(
            f"PowerShell exited with code {output.exit_code}"
        )
    return parse_records(output.stdout)
