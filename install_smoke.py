"""Install, start and uninstall the release candidate on a throwaway PC.

    python install_smoke.py <installer> [--keep-folder <folder>]

The script installs software, so it refuses to run unless the environment
variable named in ``GUARD`` is set to ``1``. Only the project's GitHub
workflows set it, on a runner that is thrown away after the job. Do not
set it on your own PC.

The steps, in order, each with its own failure sentence:

1. the machine is clean (no earlier install);
2. the installer runs silently for the current user, with a log;
3. the program folder, the Start menu and Desktop shortcuts and the
   uninstall entry under the current user's registry key all exist, and
   the entry names the project's version;
4. the installed folder is copied to ``--keep-folder`` (what the installer
   put on the PC, for the privacy scan, before the program has run);
5. the installed program runs with ``--text``, output redirected, within a
   time limit, ends with exit code 0, says that every one of the program's
   checks ran and prints each check's heading;
6. the uninstaller runs silently;
7. the folder, the shortcuts and the entry are all gone.

Standard library only, so it runs before anything is installed. The
program name, the installer identifier and the version are read from
``src/streammedic/release_facts.py`` and ``pyproject.toml``, and the checks
from ``streammedic.scan`` in the same checkout, never typed here.
Everything that touches the machine goes through a ``System`` object, so
the tests run the steps against a stand-in.
"""

import argparse
import importlib
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from release_tag import project_version

ROOT = Path(__file__).resolve().parent

# Set to "1" by the workflows only; without it the script does nothing.
GUARD = "STREAMMEDIC_INSTALL_SMOKE_ON_RUNNER"
REFUSAL = (
    f"Refusing to run: {GUARD} is not set to 1. This script installs and"
    " uninstalls the program and is made for a throwaway machine such as a"
    " GitHub runner; the project's workflows set that variable. Do not set"
    " it on your own PC."
)

INSTALL_FLAGS = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
UNINSTALL_FLAGS = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
UNINSTALLER = "unins000.exe"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
# "N of N checks ran": both numbers must be the number of checks the
# program has.
CHECKS_RAN = re.compile(r"\b(\d+) of (\d+) checks ran\b")

INSTALL_LIMIT = 600
PROGRAM_LIMIT = 120
UNINSTALL_LIMIT = 600
# The uninstaller copies itself to a temporary folder and carries on from
# there, so the process Setup started can end before the files are gone.
# The script therefore waits for the result, not for the process.
GONE_LIMIT = 120
POLL_SECONDS = 1.0


class SmokeFailure(Exception):
    """A step failed; the message is the sentence the owner reads."""


@dataclass(frozen=True)
class Facts:
    display_name: str
    installer_id: str
    version: str
    # The heading of each check the program runs, in its order.
    check_names: tuple[str, ...]

    @property
    def entry_key(self):
        """The uninstall entry Inno Setup writes: the identifier + ``_is1``."""
        return f"{UNINSTALL_KEY}\\{self.installer_id}_is1"


@dataclass(frozen=True)
class Places:
    """Where an install puts things for the current user."""

    program_folder: Path
    start_menu_link: Path
    desktop_link: Path
    program_name: str

    @property
    def program(self):
        return self.program_folder / self.program_name

    def uninstaller(self):
        return self.program_folder / UNINSTALLER

    def links(self):
        return (self.start_menu_link, self.desktop_link)


def read_check_names(root=ROOT):
    """The name of each check in ``streammedic.scan.CHECKS`` under ``root``.

    The scan module needs only the standard library, so it is imported
    from the checkout's ``src`` folder, which is put first on the path
    for the import and taken off again.
    """
    source = str(Path(root) / "src")
    sys.path.insert(0, source)
    try:
        scan = importlib.import_module("streammedic.scan")
    finally:
        sys.path.remove(source)
    return tuple(check.name for check in scan.CHECKS)


def read_facts(root=ROOT):
    names = runpy.run_path(
        str(Path(root) / "src/streammedic/release_facts.py")
    )
    return Facts(
        display_name=names["DISPLAY_NAME"],
        installer_id=names["INSTALLER_ID"],
        version=project_version(root),
        check_names=read_check_names(root),
    )


class System:
    """The machine as the steps see it. The tests replace this class."""

    def run(self, args, timeout, output_path=None):
        """Run a program; return its exit code. Raise TimeoutError."""
        raise NotImplementedError

    def exists(self, path):
        raise NotImplementedError

    def entry_values(self, key):
        """The values of the current user's registry key, or None."""
        raise NotImplementedError

    def copy_tree(self, source, target):
        raise NotImplementedError

    def read_text(self, path):
        raise NotImplementedError

    def sleep(self, seconds):
        raise NotImplementedError

    def clock(self):
        raise NotImplementedError


class RealSystem(System):
    def run(self, args, timeout, output_path=None):
        handle = None
        try:
            if output_path is not None:
                handle = open(output_path, "wb")
            done = subprocess.run(
                [str(a) for a in args],
                stdin=subprocess.DEVNULL,
                stdout=handle if handle else subprocess.DEVNULL,
                stderr=subprocess.STDOUT if handle else subprocess.DEVNULL,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise TimeoutError(str(args[0])) from error
        finally:
            if handle:
                handle.close()
        return done.returncode

    def exists(self, path):
        return Path(path).exists()

    def entry_values(self, key):
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
                values = {}
                index = 0
                while True:
                    try:
                        name, value, _kind = winreg.EnumValue(opened, index)
                    except OSError:
                        return values
                    values[name] = value
                    index += 1
        except FileNotFoundError:
            return None

    def copy_tree(self, source, target):
        shutil.copytree(source, target)

    def read_text(self, path):
        return Path(path).read_text(encoding="utf-8", errors="replace")

    def sleep(self, seconds):
        time.sleep(seconds)

    def clock(self):
        return time.monotonic()


def known_folder(folder_id):
    """A current-user shell folder (Start menu programs, Desktop) by GUID."""
    import ctypes
    from ctypes import wintypes

    class Guid(ctypes.Structure):
        _fields_ = [
            ("a", wintypes.DWORD),
            ("b", wintypes.WORD),
            ("c", wintypes.WORD),
            ("d", ctypes.c_ubyte * 8),
        ]

    import uuid

    parts = uuid.UUID(folder_id)
    guid = Guid(
        parts.time_low,
        parts.time_mid,
        parts.time_hi_version,
        (ctypes.c_ubyte * 8)(*parts.bytes[8:]),
    )
    pointer = ctypes.c_wchar_p()
    shell = ctypes.windll.shell32
    shell.SHGetKnownFolderPath.argtypes = [
        ctypes.POINTER(Guid),
        wintypes.DWORD,
        wintypes.HANDLE,
        ctypes.POINTER(ctypes.c_wchar_p),
    ]
    if shell.SHGetKnownFolderPath(
        ctypes.byref(guid), 0, None, ctypes.byref(pointer)
    ):
        raise SmokeFailure(
            "Windows could not say where the Start menu or the Desktop is."
        )
    try:
        return Path(pointer.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(pointer)


PROGRAMS_FOLDER_ID = "A77F5D77-2E2B-44C3-A6A2-ABA601054A51"
DESKTOP_FOLDER_ID = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"


def real_places(facts):
    name = facts.display_name
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise SmokeFailure(
            "LOCALAPPDATA is not set, so the per-user programs folder is"
            " unknown."
        )
    return Places(
        program_folder=Path(local) / "Programs" / name,
        start_menu_link=known_folder(PROGRAMS_FOLDER_ID) / f"{name}.lnk",
        desktop_link=known_folder(DESKTOP_FOLDER_ID) / f"{name}.lnk",
        program_name=f"{name}.exe",
    )


# --- the steps ------------------------------------------------------------


def what_is_left(system, places, facts):
    """Names of the install's traces that exist; empty when it is gone."""
    left = []
    if system.exists(places.program_folder):
        left.append(f"the program folder {places.program_folder}")
    for link in places.links():
        if system.exists(link):
            left.append(f"the shortcut {link}")
    if system.entry_values(facts.entry_key) is not None:
        left.append("the uninstall entry in the current user's registry")
    return left


def check_clean(system, places, facts):
    left = what_is_left(system, places, facts)
    if left:
        raise SmokeFailure(
            "This machine is not clean: " + "; ".join(left) + " already"
            " exist before the install. Use a fresh machine."
        )


def run_installer(system, installer, log):
    try:
        code = system.run(
            [installer, *INSTALL_FLAGS, f"/LOG={log}"], INSTALL_LIMIT
        )
    except TimeoutError:
        raise SmokeFailure(
            f"The installer did not finish within {INSTALL_LIMIT} seconds."
            f" Its log is {log}."
        )
    if code != 0:
        raise SmokeFailure(
            f"The installer ended with exit code {code}, not 0. Its log is"
            f" {log}."
        )


def check_installed(system, places, facts):
    if not system.exists(places.program_folder):
        raise SmokeFailure(
            f"After the install the program folder {places.program_folder}"
            " does not exist."
        )
    if not system.exists(places.program):
        raise SmokeFailure(
            f"After the install the program file {places.program} does not"
            " exist."
        )
    if not system.exists(places.uninstaller()):
        raise SmokeFailure(
            f"After the install the uninstaller {places.uninstaller()} does"
            " not exist."
        )
    if not system.exists(places.start_menu_link):
        raise SmokeFailure(
            f"After the install the Start menu shortcut"
            f" {places.start_menu_link} does not exist."
        )
    if not system.exists(places.desktop_link):
        raise SmokeFailure(
            f"After the install the Desktop shortcut {places.desktop_link}"
            " does not exist."
        )
    values = system.entry_values(facts.entry_key)
    if values is None:
        raise SmokeFailure(
            "After the install there is no uninstall entry under the"
            f" current user's registry key {facts.entry_key}."
        )
    shown = values.get("DisplayVersion")
    if shown != facts.version:
        raise SmokeFailure(
            f"The uninstall entry says version {shown!r}, but the project's"
            f" version is {facts.version}."
        )
    if values.get("DisplayName") != facts.display_name:
        raise SmokeFailure(
            f"The uninstall entry is named {values.get('DisplayName')!r},"
            f" not {facts.display_name!r}."
        )


def keep_folder(system, places, target):
    if system.exists(target):
        raise SmokeFailure(
            f"The folder for the copy, {target}, already exists. Give a new,"
            " empty name."
        )
    try:
        system.copy_tree(places.program_folder, target)
    except OSError as error:
        raise SmokeFailure(
            f"Copying the installed folder to {target} failed: {error}."
        )


def run_program(system, places, facts, output_path):
    """Run the installed program in text mode and check what it printed.

    Every check the program has must have run ("N of N checks ran",
    with N the number of checks), and each check's heading must start
    a line of the output.
    """
    try:
        code = system.run(
            [places.program, "--text"], PROGRAM_LIMIT, output_path
        )
    except TimeoutError:
        raise SmokeFailure(
            f"The installed program did not finish within {PROGRAM_LIMIT}"
            " seconds in text mode."
        )
    if code != 0:
        raise SmokeFailure(
            f"The installed program ended with exit code {code} in text"
            " mode, not 0."
        )
    text = system.read_text(output_path)
    found = CHECKS_RAN.search(text)
    if found is None:
        raise SmokeFailure(
            "The installed program's text output has no 'checks ran' line."
        )
    if found.group(1) != found.group(2):
        raise SmokeFailure(
            f"Only {found.group(1)} of {found.group(2)} checks ran in the"
            " installed program."
        )
    count = len(facts.check_names)
    if int(found.group(2)) != count:
        raise SmokeFailure(
            f"The installed program said {found.group(1)} of"
            f" {found.group(2)} checks ran, but the program has {count}"
            " checks."
        )
    for name in facts.check_names:
        if not re.search(rf"^{re.escape(name)}:", text, re.MULTILINE):
            raise SmokeFailure(
                f"The installed program's text output has no heading for"
                f" the check {name!r}."
            )


def run_uninstaller(system, places):
    try:
        code = system.run(
            [places.uninstaller(), *UNINSTALL_FLAGS], UNINSTALL_LIMIT
        )
    except TimeoutError:
        raise SmokeFailure(
            f"The uninstaller did not return within {UNINSTALL_LIMIT}"
            " seconds."
        )
    if code != 0:
        raise SmokeFailure(
            f"The uninstaller ended with exit code {code}, not 0."
        )


def wait_until_gone(system, places, facts):
    start = system.clock()
    while True:
        left = what_is_left(system, places, facts)
        if not left:
            return
        if system.clock() - start >= GONE_LIMIT:
            raise SmokeFailure(
                f"{GONE_LIMIT} seconds after the uninstaller returned, these"
                " were still there: " + "; ".join(left) + "."
            )
        system.sleep(POLL_SECONDS)


def smoke(system, places, facts, installer, work, kept=None, say=print):
    """Run every step; raise SmokeFailure with the sentence on the first."""
    check_clean(system, places, facts)
    say("ok: the machine had no earlier install")
    run_installer(system, installer, Path(work) / "install.log")
    say("ok: the installer ended with exit code 0")
    check_installed(system, places, facts)
    say(f"ok: folder, shortcuts and uninstall entry for {facts.version}")
    if kept is not None:
        keep_folder(system, places, kept)
        say(f"ok: the installed folder was copied to {kept}")
    run_program(system, places, facts, Path(work) / "program.txt")
    say(
        f"ok: the installed program ran all {len(facts.check_names)} checks"
        " in text mode"
    )
    run_uninstaller(system, places)
    wait_until_gone(system, places, facts)
    say("ok: the folder, the shortcuts and the uninstall entry are gone")


def main(argv=None, system=None, places=None, environ=None):
    environ = os.environ if environ is None else environ
    if environ.get(GUARD) != "1":
        print(REFUSAL)
        return 1
    parser = argparse.ArgumentParser(prog="install_smoke")
    parser.add_argument("installer")
    parser.add_argument("--keep-folder")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    system = RealSystem() if system is None else system
    try:
        installer = Path(args.installer).resolve()
        if not system.exists(installer):
            raise SmokeFailure(f"The installer {installer} does not exist.")
        facts = read_facts()
        places = places or real_places(facts)
        kept = Path(args.keep_folder).resolve() if args.keep_folder else None
        # Left behind on purpose: a failure sentence names the log in it.
        work = tempfile.mkdtemp(prefix="install-smoke-")
        smoke(system, places, facts, installer, work, kept)
    except SmokeFailure as failure:
        print(f"FAILED: {failure}")
        return 1
    print("The install, start and uninstall check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
