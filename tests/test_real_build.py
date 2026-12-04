"""One real build, checked from the outside. Opt-in: it takes minutes.

Set ``STREAMMEDIC_RUN_BUILD_TEST=1`` to run it. The build goes into a
temporary folder. The test then reads the program file's version
resource through Windows, runs the program in text mode, opens its
window once, and scans a copy of its archive with a planted marker.
"""

import ctypes
import os
import shutil
import subprocess
import sys
import time
import tomllib
import zipfile
from ctypes import wintypes
from pathlib import Path

import pytest

import build_program as bp
from buildtools import homescan, notices, qtslim
from streammedic import release_facts
from streammedic.__main__ import NO_OUTPUT_EXIT
from test_running import mutex_exists
from test_start_route import ROOT, clean_env

pytestmark = pytest.mark.skipif(
    not os.environ.get("STREAMMEDIC_RUN_BUILD_TEST"),
    reason="a real build is slow; set STREAMMEDIC_RUN_BUILD_TEST to run it",
)

NAME = release_facts.DISPLAY_NAME
BUILD_LIMIT = 900
TEXT_LIMIT = 180
WINDOW_LIMIT = 30
WM_CLOSE = 0x0010
# Invented: the scan must name the file, whoever builds.
INVENTED_USER = "Robin"
INVENTED_HOME = "C:" + chr(92) + "Users" + chr(92) + INVENTED_USER
# Tools that must never be bundled into the program.
TOOLS = ("pytest", "black", "flake8", "pyinstaller", "pip", "setuptools")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Build once into a temporary folder; return the program file."""
    base = tmp_path_factory.mktemp("build")
    dist, work = base / "out", base / "work"
    planted = dist / NAME / "planted-before-the-build.txt"
    planted.parent.mkdir(parents=True)
    planted.write_text("left over")
    started = time.monotonic()
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "build_program.py"),
            "--dist",
            str(dist),
            "--work",
            str(work),
        ],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=BUILD_LIMIT,
    )
    took = time.monotonic() - started
    assert done.returncode == 0, done.stdout[-1500:] + done.stderr[-1500:]
    print(f"\nThe build took {took:.0f} seconds.")
    print(done.stdout.strip().splitlines()[-3:])
    assert not planted.exists()
    return bp.built_program(dist, NAME)


def test_the_program_is_made(built):
    assert built.is_file()


# --- version -----------------------------------------------------------


def file_version(path: Path) -> tuple[int, int, int, int]:
    """The fixed file version Windows shows in the file's properties."""
    version = ctypes.WinDLL("version")
    size = version.GetFileVersionInfoSizeW(str(path), None)
    assert size, "the program file has no version resource"
    data = ctypes.create_string_buffer(size)
    assert version.GetFileVersionInfoW(str(path), 0, size, data)
    pointer = ctypes.c_void_p()
    length = wintypes.UINT()
    assert version.VerQueryValueW(
        data, "\\", ctypes.byref(pointer), ctypes.byref(length)
    )
    words = (wintypes.DWORD * 13).from_address(pointer.value)
    most, least = words[2], words[3]
    return most >> 16, most & 0xFFFF, least >> 16, least & 0xFFFF


def test_the_program_file_carries_the_pyproject_version(built):
    with (ROOT / "pyproject.toml").open("rb") as handle:
        typed = tomllib.load(handle)["project"]["version"]
    expected = tuple(int(part) for part in typed.split(".")) + (0,)
    assert file_version(built) == expected


# --- slim -----------------------------------------------------------------


def test_the_unused_qt_parts_are_left_out(built):
    pyside = built.parent / qtslim.SUPPORT_FOLDER / qtslim.PYSIDE_FOLDER
    for patterns in qtslim.LEFT_OUT.values():
        for pattern in patterns:
            assert not list(pyside.glob(pattern)), pattern
    for needed in (
        "Qt6Core.dll",
        "Qt6Gui.dll",
        "Qt6Widgets.dll",
        "plugins/platforms/qwindows.dll",
        "plugins/imageformats/qico.dll",
    ):
        assert (pyside / needed).is_file(), needed


def test_the_slim_program_runs_the_four_checks_in_text_mode(built):
    done = subprocess.run(
        [str(built), "--text"],
        cwd=built.parent,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=TEXT_LIMIT,
    )
    assert done.returncode == 0, done.stderr[-800:]
    assert "4 of 4 checks ran" in done.stdout, done.stdout[:800]
    for check in ("Crashes", "Services", "Devices", "Disk and memory"):
        assert check in done.stdout, check


def no_streams() -> subprocess.STARTUPINFO:
    """Start-up information that gives a child no standard streams.

    ``STARTF_USESTDHANDLES`` with all three handles left empty (NULL), and
    no handles inherited (``close_fds``, the default), is what a windowed
    program gets when it is started from a terminal without redirection:
    Python inside it then sets ``sys.stdout`` and ``sys.stderr`` to None.
    """
    info = subprocess.STARTUPINFO()
    info.dwFlags = subprocess.STARTF_USESTDHANDLES
    info.hStdInput = info.hStdOutput = info.hStdError = None
    return info


def test_text_mode_with_no_streams_exits_with_its_own_code(built):
    # DETACHED_PROCESS: no console either. A crash would show an error
    # box and never exit, so the time limit turns it into a failure.
    child = subprocess.Popen(
        [str(built), "--text"],
        cwd=built.parent,
        env=clean_env(),
        startupinfo=no_streams(),
        creationflags=subprocess.DETACHED_PROCESS,
        close_fds=True,
    )
    try:
        assert child.wait(timeout=TEXT_LIMIT) == NO_OUTPUT_EXIT
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)


# --- notices --------------------------------------------------------------


def test_the_notices_name_the_runtime_packages_only(built):
    text = (built.parent / notices.NOTICES_NAME).read_text(encoding="utf-8")
    assert "PySide6_Essentials" in text and "shiboken6" in text
    packages = text.split("Packages")[1].split("Qt, PySide6")[0].lower()
    for tool in TOOLS:
        assert f"\n{tool} " not in packages, tool
    licences = built.parent / notices.LICENSES_FOLDER
    for name in ("Qt/LGPL-3.0.txt", "Qt/GPL-3.0.txt", "Python/LICENSE.txt"):
        assert (licences / name).is_file(), name
    assert list((licences / "PyInstaller").iterdir())


def test_the_projects_licence_ships_beside_the_notices(built):
    shipped = built.parent / notices.PROJECT_LICENSE
    assert shipped.read_bytes() == (ROOT / "LICENSE").read_bytes()


# --- scan -----------------------------------------------------------------


def test_the_real_build_is_clean_and_a_planted_member_is_found(
    built, tmp_path
):
    home = Path.home()
    assert homescan.scan_folder(built.parent, str(home), home.name) == []
    # A copy of the real packed library, with one more member that holds
    # an invented builder's home folder, planted after the build.
    staged = tmp_path / "staged"
    staged.mkdir()
    library = staged / "base_library.zip"
    shutil.copyfile(built.parent / "_internal" / "base_library.zip", library)
    with zipfile.ZipFile(library, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("planted.txt", "built in " + INVENTED_HOME)
    findings = homescan.scan_folder(staged, INVENTED_HOME, INVENTED_USER)
    assert findings == [homescan.Finding("base_library.zip", "planted.txt")]


# --- the window and the mutex -------------------------------------------


def _windows_of(pid: int) -> list[int]:
    """The visible top-level windows of process ``pid``."""
    user32 = ctypes.windll.user32
    found: list[int] = []
    callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
    )

    def each(hwnd, _param):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(callback_type(each), 0)
    return found


def _real_window_env():
    """The environment for a program that must draw a real window.

    ``conftest.py`` sets ``QT_QPA_PLATFORM=offscreen`` for the whole test
    run and a child inherits it, so the program would draw no window a
    person could see. The variable is left out of the child's copy.
    """
    env = clean_env()
    env.pop("QT_QPA_PLATFORM", None)
    return env


def test_the_window_holds_the_mutex_and_closes_cleanly(built):
    """Close the window the way a person does (a close message), so the
    program's own close path runs; the mutex goes with the program."""
    if mutex_exists(release_facts.MUTEX_NAME):
        # The built program can only use the real name; a real copy (or
        # another run) holding it would make this check meaningless.
        pytest.skip("a copy of the program holds the running mutex")
    child = subprocess.Popen(
        [str(built)], cwd=built.parent, env=_real_window_env()
    )
    try:
        deadline = time.monotonic() + WINDOW_LIMIT
        windows: list[int] = []
        while time.monotonic() < deadline and not windows:
            assert child.poll() is None, "the program exited on its own"
            time.sleep(0.5)
            windows = _windows_of(child.pid)
        assert windows, "the program showed no window"
        assert mutex_exists(release_facts.MUTEX_NAME)
        for hwnd in windows:
            ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        assert child.wait(timeout=20) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
    assert not mutex_exists(release_facts.MUTEX_NAME)
