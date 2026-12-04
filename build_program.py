"""Build ``StreamMedic.exe`` with PyInstaller: the program folder a
release ships.

Run it with the project's own Python, from the repository root:

    .venv\\Scripts\\python build_program.py

The result is a one-folder, windowed program in ``dist``. One folder
starts faster than a single file (nothing is unpacked at each start) and
is flagged by antivirus tools less often. Each build:

1. removes its own output and work folders, so nothing from an earlier
   build can remain;
2. runs PyInstaller in a child process and stops when it fails;
3. leaves out the Qt modules the program does not use
   (``buildtools/qtslim.py``);
4. writes the third-party notices and licence texts
   (``buildtools/notices.py``);
5. scans every file for the building user's home-folder path and
   refuses the build when one holds it (``buildtools/homescan.py``).

The name comes from ``src/streammedic/release_facts.py`` and the version
from ``pyproject.toml``. ``--dist`` and ``--work`` choose other output
and work folders (the tests build into a temporary folder). Nothing
else outside those folders is written except PyInstaller's own cache.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# ``python -I`` leaves the script's own folder off the import path, so the
# build helpers next to this file are put on it by name.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from buildtools import homescan, notices, qtslim  # noqa: E402
from buildtools.facts import (  # noqa: E402
    ReleaseFacts,
    VersionError,
    read_facts,
    version_resource,
)

ENTRY = Path("packaging") / "entry.py"
ICON = Path("src") / "streammedic" / "assets" / "streammedic.ico"
SOURCE = Path("src")
DIST = Path("dist")
WORK = Path("build")
# The package finds its icon next to its own code, so the icon is copied
# into the program under the same package path.
DATA = ((ICON, Path("streammedic") / "assets"),)
VERSION_FILE_NAME = "version_info.txt"
USAGE_ERROR = 2

# The sentences a failed build ends with.
REMOVE_FAILED = (
    "The build stopped: the old {what} folder {folder} could not be"
    " removed ({reason}). Close the program if it is running from there,"
    " then build again."
)
TOOL_FAILED = (
    "The build stopped: PyInstaller ended with exit code {code}, so no"
    " program was made. Its own messages above say why."
)
NO_OUTPUT = (
    "The build stopped: PyInstaller reported success, but {program} is"
    " not there."
)

# Runs a command and returns its exit code; the tests stand in for it.
Runner = Callable[[Sequence[str]], int]


class BuildError(Exception):
    """A build step failed; the message is the sentence to print."""


def program_folder(dist: Path, name: str) -> Path:
    """The folder PyInstaller makes for the program inside ``dist``."""
    return dist / name


def built_program(dist: Path, name: str) -> Path:
    """Where the finished program is, built or not."""
    return program_folder(dist, name) / f"{name}.exe"


def work_folder(work: Path, name: str) -> Path:
    """This program's own folder inside ``work``."""
    return work / name


def arguments(root: Path, dist: Path, work: Path, name: str) -> list[str]:
    """The PyInstaller command line, as data."""
    own_work = work_folder(work, name)
    data = []
    for source, folder in DATA:
        data += ["--add-data", f"{root / source};{folder}"]
    return [
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        name,
        "--icon",
        str(root / ICON),
        "--version-file",
        str(own_work / VERSION_FILE_NAME),
        "--paths",
        str(root / SOURCE),
        "--distpath",
        str(dist),
        "--workpath",
        str(own_work),
        "--specpath",
        str(own_work),
        *data,
        str(root / ENTRY),
    ]


def remove_old(folder: Path, what: str) -> None:
    """Remove ``folder`` if it exists; raise BuildError if it stays."""
    try:
        if folder.exists():
            shutil.rmtree(folder)
    except OSError as error:
        raise BuildError(
            REMOVE_FAILED.format(
                what=what, folder=folder, reason=error.strerror or error
            )
        ) from error


def run_pyinstaller(arguments: Sequence[str]) -> int:
    """Run PyInstaller with this Python in a child process."""
    command = [sys.executable, "-m", "PyInstaller", *arguments]
    return subprocess.run(command, check=False).returncode


def make_program(
    root: Path,
    dist: Path,
    work: Path,
    facts: ReleaseFacts,
    runner: Runner = run_pyinstaller,
) -> Path:
    """Steps 1 and 2: empty folders, then PyInstaller; return the program.

    Raises BuildError with one of the three sentences above.
    """
    name = facts.display_name
    remove_old(program_folder(dist, name), "output")
    remove_old(work_folder(work, name), "work")
    work_folder(work, name).mkdir(parents=True)
    (work_folder(work, name) / VERSION_FILE_NAME).write_text(
        version_resource(facts), encoding="utf-8"
    )
    code = runner(arguments(root, dist, work, name))
    if code != 0:
        raise BuildError(TOOL_FAILED.format(code=code))
    program = built_program(dist, name)
    if not program.is_file():
        raise BuildError(NO_OUTPUT.format(program=program))
    return program


def finish_program(root: Path, program: Path, facts: ReleaseFacts) -> None:
    """Steps 3 to 5: slim, notices, scan. Raises BuildError on refusal."""
    folder = program.parent
    before = qtslim.folder_size(folder)
    removed = qtslim.slim(folder)
    after = qtslim.folder_size(folder)
    print(f"Left out {len(removed)} unused Qt files.")
    print(
        f"Size: {before / 2**20:.1f} MB before, {after / 2**20:.1f} MB after."
    )
    try:
        notices.write_notices(
            root, folder, program, facts.display_name, facts.version
        )
    except notices.NoticeError as error:
        raise BuildError(f"The build stopped: {error}") from error
    home = Path.home()
    findings = homescan.scan_folder(folder, str(home), home.name)
    if findings:
        raise BuildError(homescan.refusal(findings))


def build(
    root: Path = ROOT, dist: Path | None = None, work: Path | None = None
) -> int:
    """Run every step; return 0 when the program was made and passed."""
    dist = dist or root / DIST
    work = work or root / WORK
    try:
        facts = read_facts(root)
        program = make_program(root, dist, work, facts)
        finish_program(root, program, facts)
    except (BuildError, VersionError) as error:
        print(error)
        return 1
    print(f"Built {facts.display_name} {facts.version}: {program}")
    return 0


def main(argv: Sequence[str]) -> int:
    """Build the program; ``--dist`` and ``--work`` move its folders."""
    parser = argparse.ArgumentParser(prog="build_program.py")
    parser.add_argument("--dist", type=Path, help="output folder")
    parser.add_argument("--work", type=Path, help="work folder")
    try:
        options = parser.parse_args(argv)
    except SystemExit as stop:  # argparse has printed help or a usage line
        return USAGE_ERROR if stop.code else 0
    return build(ROOT, options.dist, options.work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
