"""Kinds of program, and the program names that may be shown when hidden.

A crash of a Windows component or of a tool that other programs start
needs different words than a crash of an application the person opened.
With hiding on, a program is named only when its file name equals an
entry of ``KNOWN_PROGRAMS`` (the list's spelling is shown); otherwise
it is "a program". This module only sorts names; it reads nothing.
"""

from __future__ import annotations

import re
from enum import Enum

from streammedic.listmatch import ascii_lower, listed_spelling, lower_table


class Kind(Enum):
    """What sort of program a file name belongs to."""

    WINDOWS = "windows component"
    # Ran from a Windows folder, but its name is not on the fixed list of
    # components: the folder shows where it ran, not who made it.
    WINDOWS_FOLDER = "program in a Windows folder"
    TOOL = "tool run by other programs"
    APPLICATION = "application"


# File names, lower case. Parts of Windows the person never opens.
WINDOWS_COMPONENTS = frozenset(
    {
        "applicationframehost.exe",
        "audiodg.exe",
        "backgroundtaskhost.exe",
        "cleanmgr.exe",
        "conhost.exe",
        "csrss.exe",
        "ctfmon.exe",
        "dllhost.exe",
        "dwm.exe",
        "explorer.exe",
        "fontdrvhost.exe",
        "lockapp.exe",
        "lsass.exe",
        "msmpeng.exe",
        "runtimebroker.exe",
        "searchhost.exe",
        "searchindexer.exe",
        "securityhealthservice.exe",
        "services.exe",
        "shellexperiencehost.exe",
        "sihost.exe",
        "smartscreen.exe",
        "smss.exe",
        "spoolsv.exe",
        "startmenuexperiencehost.exe",
        "svchost.exe",
        "systemsettings.exe",
        "taskhostw.exe",
        "textinputhost.exe",
        "wininit.exe",
        "winlogon.exe",
        "wmiprvse.exe",
    }
)

# File names, lower case. Tools that scripts and other programs start.
TOOLS = frozenset(
    {
        "cmd.exe",
        "cscript.exe",
        "curl.exe",
        "dotnet.exe",
        "ffmpeg.exe",
        "ffplay.exe",
        "ffprobe.exe",
        "git.exe",
        "java.exe",
        "javaw.exe",
        "node.exe",
        "perl.exe",
        "php.exe",
        "powershell.exe",
        "pwsh.exe",
        "py.exe",
        "pythonw.exe",
        "ruby.exe",
        "wscript.exe",
    }
)

# File names of common applications, in their usual spelling.
APPLICATIONS = (
    "chrome.exe",
    "Code.exe",
    "Discord.exe",
    "EXCEL.EXE",
    "firefox.exe",
    "msedge.exe",
    "mspaint.exe",
    "notepad.exe",
    "obs64.exe",
    "OUTLOOK.EXE",
    "POWERPNT.EXE",
    "Resolve.exe",
    "Spotify.exe",
    "steam.exe",
    "steamwebhelper.exe",
    "Teams.exe",
    "vlc.exe",
    "WINWORD.EXE",
)
# Python file names that are shown; other versions are "a program".
PYTHONS = (
    "python.exe",
    "python3.exe",
    "python3.11.exe",
    "python3.12.exe",
    "python3.13.exe",
    "python3.14.exe",
    "pythonw.exe",
)

KNOWN_PROGRAMS = tuple(
    sorted({*WINDOWS_COMPONENTS, *TOOLS, *APPLICATIONS, *PYTHONS})
)
_BY_LOWER = lower_table(KNOWN_PROGRAMS)

# python.exe, python3.exe, python3.12.exe, pythonw3.exe and so on.
_PYTHON = re.compile(r"pythonw?\d*(\.\d+)*\.exe")
# The folders Windows' own components run from, below the Windows
# folder of any drive (lower case).
SYSTEM_FOLDERS = frozenset(
    {"windows", "windows\\system32", "windows\\syswow64"}
)
_DRIVE = re.compile(r"[A-Za-z]:")


def known_program(file_name: object) -> str | None:
    """The list's spelling of ``file_name``, or None if it is not listed.

    Only a plain ASCII name can match, so no look-alike letter can stand
    in for a listed one. Nothing of ``file_name`` is returned.
    """
    return listed_spelling(file_name, _BY_LOWER)


def in_system_folder(folder: str) -> bool:
    """True when ``folder`` is the Windows folder or its system folder."""
    parts = folder.replace("/", "\\").split("\\")
    if len(parts) < 2 or not _DRIVE.fullmatch(parts[0]):
        return False
    return "\\".join(parts[1:]).lower() in SYSTEM_FOLDERS


def kind_of(file_name: str, in_system: bool | None = None) -> Kind:
    """Sort a program's file name into its kind.

    A Windows component's name counts as part of Windows only when it
    ran from the Windows system folder (``in_system`` true), or when
    that is not known (None); from any other folder it is an ordinary
    application.
    """
    # Only a plain ASCII name can be of a listed kind: no look-alike
    # letter may fold onto a listed name.
    name = ascii_lower(file_name)
    if name is None:
        return Kind.APPLICATION
    if name in WINDOWS_COMPONENTS:
        if in_system is None or in_system:
            return Kind.WINDOWS
        return Kind.APPLICATION
    if name in TOOLS or _PYTHON.fullmatch(name):
        return Kind.TOOL
    return Kind.APPLICATION


def kind_by_place(file_name: str, in_system: bool | None) -> Kind:
    """The kind of a program, from its name and where it ran from.

    The name decides (``kind_of``): a Windows component's name is part of
    Windows, a tool's name a tool. Any other program that ran from the
    Windows folder or its system folders (``in_system`` true, as the
    collector found by an exact comparison) is a program in a Windows
    folder: it may be part of Windows or a maker's helper installed
    there, so it is not called part of Windows.
    """
    kind = kind_of(file_name, in_system)
    if in_system is True and kind is Kind.APPLICATION:
        return Kind.WINDOWS_FOLDER
    return kind
