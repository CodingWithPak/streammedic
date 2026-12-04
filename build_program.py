"""Build ``PC Health Check.exe`` with PyInstaller.

Run it with the project's own Python:

    .venv\\Scripts\\python build_program.py

The result is a one-folder, windowed program in ``dist``. One folder
starts faster than a single file (nothing is unpacked at each start) and
is flagged by antivirus tools less often. Every path is worked out from
this file's own folder; nothing outside the repository is written except
PyInstaller's own cache.

The settings are plain data at the top so tests can check them without
running a build.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

NAME = "PC Health Check"
# The program's own file name, and the folder PyInstaller puts it in.
EXE_NAME = NAME + ".exe"
ENTRY = Path("packaging") / "entry.py"
ICON = Path("src") / "pchealth" / "assets" / "pchealth.ico"
SOURCE = Path("src")
DIST = Path("dist")
WORK = Path("build")
# The package finds its icon next to its own code, so the icon is copied
# into the program under the same package path.
DATA = ((ICON, Path("pchealth") / "assets"),)
# Four numbers, as Windows wants them. The Python package version
# (pyproject.toml) is the source; a test keeps the two equal.
VERSION = (0, 0, 0, 0)
COMPANY = ""
FILE_DESCRIPTION = NAME
PRODUCT_NAME = NAME
VERSION_FILE_NAME = "version_info.txt"
USAGE_ERROR = 2


def built_program(root: Path = ROOT) -> Path:
    """Where the finished program is, built or not."""
    return root / DIST / NAME / EXE_NAME


def version_text() -> str:
    """The version-info resource, in the text form PyInstaller reads."""
    numbers = ", ".join(str(part) for part in VERSION)
    dotted = ".".join(str(part) for part in VERSION)
    return (
        "VSVersionInfo(\n"
        f"  ffi=FixedFileInfo(filevers=({numbers}), "
        f"prodvers=({numbers}), mask=0x3f, flags=0x0, OS=0x40004, "
        "fileType=0x1, subtype=0x0, date=(0, 0)),\n"
        "  kids=[\n"
        "    StringFileInfo([StringTable('040904B0', [\n"
        f"      StringStruct('CompanyName', '{COMPANY}'),\n"
        f"      StringStruct('FileDescription', '{FILE_DESCRIPTION}'),\n"
        f"      StringStruct('FileVersion', '{dotted}'),\n"
        f"      StringStruct('InternalName', '{NAME}'),\n"
        f"      StringStruct('OriginalFilename', '{EXE_NAME}'),\n"
        f"      StringStruct('ProductName', '{PRODUCT_NAME}'),\n"
        f"      StringStruct('ProductVersion', '{dotted}')])]),\n"
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])])\n"
        "  ]\n"
        ")\n"
    )


def arguments(root: Path = ROOT) -> list[str]:
    """The PyInstaller command line, as data."""
    data = []
    for source, folder in DATA:
        data += ["--add-data", f"{root / source};{folder}"]
    return [
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        NAME,
        "--icon",
        str(root / ICON),
        "--version-file",
        str(root / WORK / VERSION_FILE_NAME),
        "--paths",
        str(root / SOURCE),
        "--distpath",
        str(root / DIST),
        "--workpath",
        str(root / WORK),
        "--specpath",
        str(root / WORK),
        *data,
        str(root / ENTRY),
    ]


def build(root: Path = ROOT) -> int:
    """Run the build; return 0 when the program exists afterwards."""
    from PyInstaller import __main__ as pyinstaller

    (root / WORK).mkdir(exist_ok=True)
    (root / WORK / VERSION_FILE_NAME).write_text(
        version_text(), encoding="utf-8"
    )
    pyinstaller.run(arguments(root))
    program = built_program(root)
    if not program.is_file():
        print(f"The build did not produce {EXE_NAME}.")
        return 1
    print(f"Built: {DIST / NAME / EXE_NAME}")
    return 0


def main(argv: list[str]) -> int:
    """Build the program; the script takes no options."""
    if argv:
        print("Usage: build_program.py")
        return USAGE_ERROR
    return build()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
