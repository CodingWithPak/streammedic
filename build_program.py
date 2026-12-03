"""Build ``PC Health Check.exe`` with PyInstaller.

Run it through ``Build Program.bat`` or with the project's own Python:

    .venv\\Scripts\\python build_program.py

The result is a one-folder, windowed program in ``dist``. One folder
starts faster than a single file (nothing is unpacked at each start) and
is flagged by antivirus tools less often. Every path is worked out from
this file's own folder; nothing outside the repository is written except
PyInstaller's own cache.

A finished build also gets a stamp beside the program: a fingerprint of
the source it was made from. ``build_program.py --check`` compares that
stamp with the source as it is now, using the standard library only, so
the launcher and the tests can tell a build that is out of date.

The settings are plain data at the top so tests can check them without
running a build.
"""

from __future__ import annotations

import hashlib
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
# The source a build is made from: the package and the entry file.
PACKAGE = SOURCE / "pchealth"
STAMP_NAME = "source-fingerprint.txt"
# Caches and compiled files are made by running the code, not part of it.
SKIPPED_FOLDER = "__pycache__"
COMPILED_SUFFIXES = (".pyc", ".pyo")

# Exit codes and lines of ``--check``.
CHECK_CURRENT = 0
CHECK_STALE = 1
CHECK_NO_BUILD = 2
# Kept apart from the check's codes, so a mistyped option is never read
# as an answer.
USAGE_ERROR = 3
CURRENT_MESSAGE = "The built program matches the source."
UNREADABLE_STAMP_MESSAGE = (
    "The built program's record of its source cannot be read. "
    'Run "Build Program.bat".'
)
UNREADABLE_SOURCE_MESSAGE = (
    "The source cannot be read in full, so the built program is treated "
    "as older than it."
)
STALE_MESSAGE = (
    'The built program is older than the source. Run "Build Program.bat".'
)
NO_STAMP_MESSAGE = (
    "The built program has no record of its source. "
    'Run "Build Program.bat".'
)
NO_BUILD_MESSAGE = 'There is no built program. Run "Build Program.bat".'


def built_program(root: Path = ROOT) -> Path:
    """Where the finished program is, built or not."""
    return root / DIST / NAME / EXE_NAME


def stamp_path(root: Path = ROOT) -> Path:
    """Where the build's source fingerprint is kept, beside the program."""
    return built_program(root).parent / STAMP_NAME


def source_files(root: Path = ROOT) -> list[Path]:
    """The files a build is made from, relative to ``root``, sorted."""
    package = root / PACKAGE
    found = [
        path.relative_to(root)
        for path in package.rglob("*")
        if path.is_file()
        and SKIPPED_FOLDER not in path.relative_to(package).parts
        and path.suffix not in COMPILED_SUFFIXES
    ]
    found.append(ENTRY)
    return sorted(found, key=lambda path: path.as_posix())


def source_fingerprint(root: Path = ROOT) -> str:
    """One SHA-256, in hex, over every source file's path and bytes.

    Bytes are read as they are on disk, line endings included. Each
    path and each file's length go in before its bytes, so moving bytes
    from one file to the next still changes the result.
    """
    digest = hashlib.sha256()
    for relative in source_files(root):
        content = (root / relative).read_bytes()
        digest.update(relative.as_posix().encode("utf-8") + b"\0")
        digest.update(str(len(content)).encode("ascii") + b"\0")
        digest.update(content)
    return digest.hexdigest()


def check(root: Path = ROOT) -> int:
    """Say in one line whether the build matches the source; return a code.

    CHECK_CURRENT when the stamp equals the fingerprint, CHECK_STALE when
    it differs, is missing or cannot be read, or when the source cannot be
    read in full; CHECK_NO_BUILD when there is no program.
    """
    if not built_program(root).is_file():
        print(NO_BUILD_MESSAGE)
        return CHECK_NO_BUILD
    stamp = stamp_path(root)
    if not stamp.is_file():
        print(NO_STAMP_MESSAGE)
        return CHECK_STALE
    try:
        recorded = stamp.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        print(UNREADABLE_STAMP_MESSAGE)
        return CHECK_STALE
    try:
        current = source_fingerprint(root)
    except OSError:
        print(UNREADABLE_SOURCE_MESSAGE)
        return CHECK_STALE
    if recorded != current:
        print(STALE_MESSAGE)
        return CHECK_STALE
    print(CURRENT_MESSAGE)
    return CHECK_CURRENT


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
    """Run the build; return 0 when the program exists afterwards.

    The old stamp is removed first and a new one written only after a
    build that produced the program, so a failed build has no stamp.
    """
    from PyInstaller import __main__ as pyinstaller

    stamp_path(root).unlink(missing_ok=True)
    # Taken before the build, so the stamp names the source it read.
    fingerprint = source_fingerprint(root)
    (root / WORK).mkdir(exist_ok=True)
    (root / WORK / VERSION_FILE_NAME).write_text(
        version_text(), encoding="utf-8"
    )
    pyinstaller.run(arguments(root))
    program = built_program(root)
    if not program.is_file():
        print(f"The build did not produce {EXE_NAME}.")
        return 1
    stamp_path(root).write_text(fingerprint + "\n", encoding="ascii")
    print(f"Built: {DIST / NAME / EXE_NAME}")
    return 0


def main(argv: list[str]) -> int:
    """Build, or with ``--check`` only check the existing build."""
    if argv == ["--check"]:
        return check()
    if argv:
        print("Usage: build_program.py [--check]")
        return USAGE_ERROR
    return build()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
