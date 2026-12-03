"""``Create Desktop Shortcut.bat`` writes a correct shortcut.

The script takes its destination from ``PCHEALTH_SHORTCUT_DIR`` when
that is set. That variable exists for these tests only: normally the
script asks Windows for the Desktop folder. The tests write into a
temporary folder and read the shortcut back through Windows itself.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_start_route import ROOT, clean_env

from pchealth import powershell

SCRIPT = "Create Desktop Shortcut.bat"
HELPER = "Create Desktop Shortcut.ps1"
LINK = "PC Health Check.lnk"
LIMIT = 90
CMD = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"

needs_venv = pytest.mark.skipif(
    not (ROOT / ".venv" / "Scripts" / "pythonw.exe").is_file(),
    reason="the project is not set up",
)

READ_LINK = (
    "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
    "$s.TargetPath;$s.Arguments;$s.WorkingDirectory;$s.IconLocation;"
    "$s.WindowStyle"
)


def run_script(folder, destination, cwd=None):
    env = clean_env()
    env["PCHEALTH_SHORTCUT_DIR"] = str(destination)
    # Some shells set this to keep the current folder out of the program
    # search; a normal double-click does not, so the tests leave it out.
    for name in list(env):
        if name.casefold() == "nodefaultcurrentdirectoryinexepath":
            del env[name]
    return subprocess.run(
        [str(CMD), "/c", str(folder / SCRIPT)],
        cwd=cwd or folder,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=LIMIT,
    )


def read_link(path):
    env = clean_env()
    env["LNK"] = str(path)
    done = subprocess.run(
        [
            str(powershell.powershell_path()),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            READ_LINK,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=LIMIT,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


def same(first, second):
    return os.path.normcase(os.path.normpath(first)) == os.path.normcase(
        os.path.normpath(second)
    )


def test_the_script_files_exist_at_the_repository_root():
    assert (ROOT / SCRIPT).is_file()
    assert (ROOT / HELPER).is_file()


ICON_PARTS = ("src", "pchealth", "assets", "pchealth.ico")
BUILT_PARTS = ("dist", "PC Health Check", "PC Health Check.exe")
VENV_PARTS = (".venv", "Scripts", "pythonw.exe")
GET_ID = (
    "$i=(New-Object -ComObject Shell.Application)"
    ".NameSpace((Split-Path $env:LNK))"
    ".ParseName((Split-Path -Leaf $env:LNK));"
    "$i.ExtendedProperty('System.AppUserModel.ID')"
)


def make_copy(tmp_path, built, venv=True):
    """A copy of the scripts with stand-in files, so the target choice
    is tested without a real build or environment."""
    copy = tmp_path / "copy"
    copy.mkdir()
    for name in (SCRIPT, HELPER):
        shutil.copy(ROOT / name, copy / name)
    icon = copy.joinpath(*ICON_PARTS)
    icon.parent.mkdir(parents=True)
    shutil.copy(ROOT.joinpath(*ICON_PARTS), icon)
    stand_ins = ([BUILT_PARTS] if built else []) + (
        [VENV_PARTS] if venv else []
    )
    for parts in stand_ins:
        target = copy.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"stand-in")
    destination = tmp_path / "desktop"
    destination.mkdir()
    return copy, destination


def read_app_id(path):
    env = clean_env()
    env["LNK"] = str(path)
    done = subprocess.run(
        [
            str(powershell.powershell_path()),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            GET_ID,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=LIMIT,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_without_a_build_the_shortcut_uses_the_interpreter_and_says_so(
    tmp_path,
):
    copy, destination = make_copy(tmp_path, built=False)
    done = run_script(copy, destination)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "not built" in done.stdout
    assert "Build Program.bat" in done.stdout
    assert "interpreter" in done.stdout
    target, arguments, folder, icon, style = read_link(destination / LINK)
    assert same(target, str(copy.joinpath(*VENV_PARTS)))
    assert arguments == "-I -m pchealth"
    assert same(folder, str(copy))
    icon_file, _comma, index = icon.rpartition(",")
    assert same(icon_file, str(copy.joinpath(*ICON_PARTS)))
    assert index == "0"
    assert style == "1"


def test_with_a_build_the_shortcut_targets_the_program(tmp_path):
    copy, destination = make_copy(tmp_path, built=True)
    done = run_script(copy, destination)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "not built" not in done.stdout
    target, arguments, _folder, icon, _style = read_link(destination / LINK)
    assert same(target, str(copy.joinpath(*BUILT_PARTS)))
    assert arguments == ""
    icon_file, _comma, index = icon.rpartition(",")
    assert same(icon_file, str(copy.joinpath(*ICON_PARTS)))
    assert index == "0"


def test_a_build_alone_is_enough_without_a_venv(tmp_path):
    copy, destination = make_copy(tmp_path, built=True, venv=False)
    done = run_script(copy, destination)
    assert done.returncode == 0, done.stdout + done.stderr
    target = read_link(destination / LINK)[0]
    assert same(target, str(copy.joinpath(*BUILT_PARTS)))


@pytest.mark.parametrize("built", [True, False])
def test_the_shortcut_carries_the_windows_taskbar_identifier(tmp_path, built):
    from pchealth.window import app

    copy, destination = make_copy(tmp_path, built=built)
    assert run_script(copy, destination).returncode == 0
    assert read_app_id(destination / LINK) == app.APP_ID


def test_the_script_uses_the_same_identifier_as_the_window():
    from pchealth.window import app

    text = (ROOT / HELPER).read_text(encoding="utf-8")
    assert f"'{app.APP_ID}'" in text


@needs_venv
def test_running_it_twice_leaves_one_shortcut(tmp_path):
    for _ in range(2):
        assert run_script(ROOT, tmp_path).returncode == 0
    assert [p.name for p in tmp_path.iterdir()] == [LINK]


@needs_venv
def test_review_u6_a_missing_destination_folder_is_an_error(tmp_path):
    # Review round 4 (U6): the script writes one file and nothing else,
    # so it does not make a missing folder.
    folder = tmp_path / "later"
    done = run_script(ROOT, folder)
    assert done.returncode != 0
    assert not folder.exists()
    assert list(tmp_path.iterdir()) == []


def test_without_a_venv_it_says_what_to_do_and_creates_nothing(tmp_path):
    copy = tmp_path / "copy"
    copy.mkdir()
    for name in (SCRIPT, HELPER):
        shutil.copy(ROOT / name, copy / name)
    destination = tmp_path / "desktop"
    destination.mkdir()
    done = run_script(copy, destination)
    assert done.returncode != 0
    assert "python -m venv .venv" in done.stdout
    assert list(destination.iterdir()) == []
    assert not (copy / ".venv").exists()


@needs_venv
def test_review_u3_a_powershell_in_the_current_folder_is_never_run(tmp_path):
    # Review round 4 (U3): with "powershell" by bare name, cmd.exe runs
    # a program of that name from the current folder first.
    here = tmp_path / "here"
    here.mkdir()
    marker = here / "fake-ran.txt"
    for name in ("powershell.cmd", "powershell.bat"):
        (here / name).write_text(
            f"@echo ran> {marker.name}\r\n@exit /b 9\r\n", encoding="ascii"
        )
    destination = tmp_path / "desktop"
    destination.mkdir()
    done = run_script(ROOT, destination, cwd=here)
    assert not marker.exists()
    assert done.returncode == 0, done.stdout + done.stderr
    assert (destination / LINK).is_file()


BARE_POWERSHELL = re.compile(
    r"(?im)^\s*(?:start\s+\S*\s*)?powershell(?:\.exe)?\b"
)
FULL_POWERSHELL = (
    '"%SystemRoot%'
    + chr(92)
    + "System32"
    + chr(92)
    + "WindowsPowerShell"
    + chr(92)
    + "v1.0"
    + chr(92)
    + 'powershell.exe"'
)


def test_every_batch_file_starts_powershell_by_its_full_path():
    for script in sorted(ROOT.glob("*.bat")):
        text = script.read_text(encoding="utf-8")
        assert not BARE_POWERSHELL.search(text), script.name
        for line in text.splitlines():
            if "powershell" in line.lower() and not line.lstrip().startswith(
                ("rem", "echo")
            ):
                assert FULL_POWERSHELL in line, (script.name, line)


def test_no_committed_script_names_a_drive_or_a_user_folder():
    drive_path = re.compile(r"[a-z]:[" + chr(92) + "/]", re.IGNORECASE)
    for name in (SCRIPT, HELPER):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert not drive_path.search(text)
