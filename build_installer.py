"""Build the program afresh and package it into an Inno Setup installer.

Run it with the project's own Python, from the repository root:

    .venv\\Scripts\\python build_installer.py

Each run:

1. finds Inno Setup's compiler (``ISCC.exe``) before anything else, so a
   missing compiler stops the run before the slow build;
2. builds the program from the source with ``build_program.py``, always
   afresh (an old build is never packaged);
3. empties the installer's output folder and compiles
   ``packaging/installer.iss``, passing every name, identifier and the
   version as ``/D`` definitions (the script holds no facts);
4. writes ``<installer>.sha256`` beside the installer, holding the digest
   and the bare file name, and prints the digest.

The program goes to ``dist\\<display name>`` and the installer to
``dist\\installer``; ``--dist`` and ``--work`` choose other folders.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import runpy
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# ``python -I`` leaves the script's own folder off the import path, so the
# build script and its helpers next to this file are put on it by name.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import build_program as bp  # noqa: E402
from buildtools.facts import (  # noqa: E402
    FACTS_FILE,
    ReleaseFacts,
    VersionError,
    read_facts,
)

SCRIPT = Path("packaging") / "installer.iss"
# The program's own icon becomes the setup file's icon; its square
# 256-pixel preview fills the wizard's small image (Inno Setup takes .bmp
# or .png there, not .ico).
SETUP_ICON = bp.ICON
WIZARD_LOGO = bp.ICON.parent / "logo-256.png"
# The large picture on the wizard's first and last pages: 534x1022, the
# size Inno Setup advises for the biggest screens; it shrinks it to fit.
WIZARD_PICTURE = bp.ICON.parent / "wizard-image.png"
INSTALLER_FOLDER = "installer"
COMPILER = "ISCC.exe"
INNO_FOLDER = "Inno Setup 6"
# The standard folders Inno Setup installs into, as environment variables
# and the folder under each: both Program Files folders, then the
# per-user programs folder an install without administrator rights uses.
COMPILER_HOMES = (
    ("ProgramFiles(x86)", Path(INNO_FOLDER)),
    ("ProgramFiles", Path(INNO_FOLDER)),
    ("LOCALAPPDATA", Path("Programs") / INNO_FOLDER),
)
CHUNK = 2**20

# The three sentences a failed packaging step ends with.
NO_COMPILER = (
    "The installer was not made: Inno Setup's compiler (ISCC.exe) was not"
    " found on the path, in either Program Files folder or in the per-user"
    " programs folder. Install Inno Setup 6, then build again."
)
COMPILE_FAILED = (
    "The installer was not made: Inno Setup's compiler ended with exit"
    " code {code}. Its own messages above say why."
)
NO_INSTALLER = (
    "The installer was not made: the compiler reported success, but"
    " {installer} is not there."
)

# Runs a command and returns its exit code; the tests stand in for it.
Runner = Callable[[Sequence[str]], int]
# Finds a program on a search path, like ``shutil.which``.
Which = Callable[..., "str | None"]


class InstallerError(Exception):
    """A packaging step failed; the message is the sentence to print."""


@dataclass(frozen=True)
class InstallerFacts:
    """Everything the installer script receives as a definition."""

    release: ReleaseFacts
    taskbar_id: str
    installer_id: str
    mutex_name: str


def read_installer_facts(root: Path) -> InstallerFacts:
    """The release facts plus the identifiers only the installer needs.

    Raises ``VersionError`` when the version cannot become a Windows one.
    """
    release = read_facts(root)
    names = runpy.run_path(str(root / FACTS_FILE))
    return InstallerFacts(
        release=release,
        taskbar_id=names["TASKBAR_ID"],
        installer_id=names["INSTALLER_ID"],
        mutex_name=names["MUTEX_NAME"],
    )


def find_compiler(
    env: Mapping[str, str] = os.environ, which: Which = shutil.which
) -> Path | None:
    """Inno Setup's compiler: on the path first, then the standard folders.

    Returns None when it is in none of them.
    """
    on_path = which(COMPILER, path=env.get("PATH"))
    if on_path:
        return Path(on_path)
    for variable, folder in COMPILER_HOMES:
        base = env.get(variable)
        if base:
            candidate = Path(base) / folder / COMPILER
            if candidate.is_file():
                return candidate
    return None


def installer_name(facts: ReleaseFacts) -> str:
    """``StreamMedic-Setup-<version>.exe``, from the display name."""
    stem = facts.display_name.replace(" ", "-")
    return f"{stem}-Setup-{facts.version}.exe"


def installer_folder(dist: Path) -> Path:
    """The folder the installer is compiled into."""
    return dist / INSTALLER_FOLDER


def definitions(facts: InstallerFacts, root: Path, source: Path) -> list[str]:
    """The ``/D`` definitions the installer script requires, as data.

    Files are passed as full paths, so the compiler never resolves them
    against the script's own folder.
    """
    values = {
        "ReleaseVersion": facts.release.version,
        "DisplayName": facts.release.display_name,
        "TaskbarId": facts.taskbar_id,
        "InstallerId": facts.installer_id,
        "MutexName": facts.mutex_name,
        "SourceFolder": str(source),
        "SetupIcon": str(root / SETUP_ICON),
        "WizardLogo": str(root / WIZARD_LOGO),
        "WizardPicture": str(root / WIZARD_PICTURE),
    }
    return [f"/D{name}={value}" for name, value in values.items()]


def compiler_command(
    compiler: Path,
    root: Path,
    facts: InstallerFacts,
    source: Path,
    output: Path,
) -> list[str]:
    """The full compiler command line, as data."""
    stem = Path(installer_name(facts.release)).stem
    return [
        str(compiler),
        *definitions(facts, root, source),
        f"/O{output}",
        f"/F{stem}",
        str(root / SCRIPT),
    ]


def run_compiler(command: Sequence[str]) -> int:
    """Run the compiler in a child process; return its exit code."""
    return subprocess.run(command, check=False).returncode


def sha256_of(path: Path) -> str:
    """The file's SHA-256 digest as lowercase hex."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksum(installer: Path) -> tuple[str, Path]:
    """Write ``<installer>.sha256`` in the common ``sha256sum`` form.

    Returns the digest and the checksum file.
    """
    digest = sha256_of(installer)
    checksum = installer.with_name(installer.name + ".sha256")
    checksum.write_text(f"{digest}  {installer.name}\n", encoding="ascii")
    return digest, checksum


def compile_installer(
    compiler: Path,
    root: Path,
    facts: InstallerFacts,
    program: Path,
    dist: Path,
    runner: Runner = run_compiler,
) -> Path:
    """Steps 3 and 4: an empty output folder, the compile, the checksum.

    ``program`` is the built program file; its folder is packaged.
    Returns the installer. Raises InstallerError or BuildError.
    """
    output = installer_folder(dist)
    bp.remove_old(output, "installer")
    output.mkdir(parents=True)
    code = runner(
        compiler_command(compiler, root, facts, program.parent, output)
    )
    if code != 0:
        raise InstallerError(COMPILE_FAILED.format(code=code))
    installer = output / installer_name(facts.release)
    if not installer.is_file():
        raise InstallerError(NO_INSTALLER.format(installer=installer))
    return installer


def build_fresh_program(
    root: Path, dist: Path, work: Path, facts: ReleaseFacts
) -> Path:
    """Step 2: the whole program build; return the program file."""
    program = bp.make_program(root, dist, work, facts)
    bp.finish_program(root, program, facts)
    return program


def build_installer(
    root: Path = ROOT,
    dist: Path | None = None,
    work: Path | None = None,
    locate: Callable[[], Path | None] = find_compiler,
    make_program: Callable[..., Path] = build_fresh_program,
    runner: Runner = run_compiler,
) -> int:
    """Run every step; return 0 when the installer and checksum exist."""
    dist = (dist or root / bp.DIST).resolve()
    work = (work or root / bp.WORK).resolve()
    try:
        facts = read_installer_facts(root)
        compiler = locate()
        if compiler is None:
            raise InstallerError(NO_COMPILER)
        program = make_program(root, dist, work, facts.release)
        installer = compile_installer(
            compiler, root, facts, program, dist, runner
        )
        digest, checksum = write_checksum(installer)
    except (InstallerError, bp.BuildError, VersionError) as error:
        print(error)
        return 1
    print(f"Installer: {installer}")
    print(f"Checksum file: {checksum}")
    print(f"SHA-256: {digest}")
    return 0


def main(argv: Sequence[str]) -> int:
    """Build the installer; ``--dist`` and ``--work`` move its folders."""
    parser = argparse.ArgumentParser(prog="build_installer.py")
    parser.add_argument("--dist", type=Path, help="output folder")
    parser.add_argument("--work", type=Path, help="work folder")
    try:
        options = parser.parse_args(argv)
    except SystemExit as stop:  # argparse has printed help or a usage line
        return bp.USAGE_ERROR if stop.code else 0
    # The tools print straight to the console; flushing each of this
    # script's lines keeps a saved log in the order things happened.
    sys.stdout.reconfigure(line_buffering=True)
    return build_installer(ROOT, options.dist, options.work)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
