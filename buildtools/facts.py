"""The release facts and the version, as the build reads them.

The names and identifiers come from ``src/streammedic/release_facts.py`` of
the source being built, read by path, so the build never picks up an
installed copy of the package from somewhere else. The version comes
from ``pyproject.toml``, the only place it is typed.
"""

from __future__ import annotations

import runpy
from dataclasses import dataclass
from pathlib import Path

from release_tag import VERSION_FORM, project_version

FACTS_FILE = Path("src") / "streammedic" / "release_facts.py"
# Windows keeps each part of a file version in 16 bits.
LARGEST_PART = 0xFFFF


class VersionError(ValueError):
    """The version in ``pyproject.toml`` cannot become a Windows version."""


@dataclass(frozen=True)
class ReleaseFacts:
    """What the build stamps into the program and its notices."""

    display_name: str
    version: str
    windows_version: tuple[int, int, int, int]


def windows_version(version: str) -> tuple[int, int, int, int]:
    """Three dot-separated numbers as Windows' four, the last one 0.

    Raises ``VersionError`` with a sentence when the text is not three
    numbers or a number is too large for Windows.
    """
    if not VERSION_FORM.fullmatch(version):
        raise VersionError(
            f"The version {version!r} in pyproject.toml is not three"
            " dot-separated numbers."
        )
    major, minor, patch = (int(part) for part in version.split("."))
    if max(major, minor, patch) > LARGEST_PART:
        raise VersionError(
            f"The version {version} has a part above {LARGEST_PART},"
            " which Windows cannot store."
        )
    return major, minor, patch, 0


def read_facts(root: Path) -> ReleaseFacts:
    """Read the display name and the version from the source at ``root``."""
    names = runpy.run_path(str(root / FACTS_FILE))
    version = project_version(root)
    return ReleaseFacts(
        display_name=names["DISPLAY_NAME"],
        version=version,
        windows_version=windows_version(version),
    )


def version_resource(facts: ReleaseFacts) -> str:
    """The version-info resource, in the text form PyInstaller reads."""
    numbers = ", ".join(str(part) for part in facts.windows_version)
    dotted = ".".join(str(part) for part in facts.windows_version)
    name = facts.display_name
    return (
        "VSVersionInfo(\n"
        f"  ffi=FixedFileInfo(filevers=({numbers}), "
        f"prodvers=({numbers}), mask=0x3f, flags=0x0, OS=0x40004, "
        "fileType=0x1, subtype=0x0, date=(0, 0)),\n"
        "  kids=[\n"
        "    StringFileInfo([StringTable('040904B0', [\n"
        "      StringStruct('CompanyName', ''),\n"
        f"      StringStruct('FileDescription', '{name}'),\n"
        f"      StringStruct('FileVersion', '{dotted}'),\n"
        f"      StringStruct('InternalName', '{name}'),\n"
        f"      StringStruct('OriginalFilename', '{name}.exe'),\n"
        f"      StringStruct('ProductName', '{name}'),\n"
        f"      StringStruct('ProductVersion', '{dotted}')])]),\n"
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])])\n"
        "  ]\n"
        ")\n"
    )
