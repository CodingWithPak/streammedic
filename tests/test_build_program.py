"""The build script's settings, as data; no build runs here.

A real build takes a while, so the one test that runs it is skipped
unless ``PCHEALTH_RUN_BUILD_TEST`` is set.
"""

import os
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

import build_program as bp
from test_start_route import ROOT, clean_env


def option(args, name):
    return args[args.index(name) + 1]


def test_the_program_is_windowed_one_folder_and_named():
    args = bp.arguments(ROOT)
    assert "--windowed" in args
    assert "--onedir" in args
    assert "--onefile" not in args
    assert option(args, "--name") == "PC Health Check"
    assert bp.built_program(ROOT) == (
        ROOT / "dist" / "PC Health Check" / "PC Health Check.exe"
    )


def test_the_icon_is_the_projects_own_and_exists():
    args = bp.arguments(ROOT)
    icon = Path(option(args, "--icon"))
    assert icon == ROOT / "src" / "pchealth" / "assets" / "pchealth.ico"
    assert icon.is_file()


def test_the_icon_is_shipped_where_the_window_looks_for_it():
    from pchealth.window import app

    source, _semicolon, folder = option(
        bp.arguments(ROOT), "--add-data"
    ).partition(";")
    assert Path(source) == app.ICON_PATH
    # The window reads <package folder>/assets/<name>; inside the program
    # the package folder is "pchealth", so the data goes to
    # pchealth/assets.
    assert Path(folder) == Path("pchealth") / app.ICON_PATH.parent.name


def test_the_version_details_name_the_product():
    text = bp.version_text()
    assert "StringStruct('FileDescription', 'PC Health Check')" in text
    assert "StringStruct('ProductName', 'PC Health Check')" in text
    assert "StringStruct('OriginalFilename', 'PC Health Check.exe')" in text


def test_the_version_text_is_what_pyinstaller_can_read():
    from PyInstaller.utils.win32 import versioninfo

    names = {k: getattr(versioninfo, k) for k in dir(versioninfo)}
    info = eval(bp.version_text(), names)  # noqa: S307 - our own text
    assert info.kids[0].kids[0].kids


def test_the_version_numbers_match_the_package_version():
    with (ROOT / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)["project"]["version"]
    # Windows wants four numbers; the package version has three.
    assert ".".join(str(part) for part in bp.VERSION[:3]) == project
    assert len(bp.VERSION) == 4


def test_the_entry_point_runs_the_same_start_as_the_interpreter():
    text = (ROOT / bp.ENTRY).read_text(encoding="utf-8")
    assert "from pchealth.__main__ import start" in text
    assert "sys.exit(start())" in text


def test_every_path_in_the_command_is_inside_the_repository():
    args = bp.arguments(ROOT)
    paths = [
        option(args, name)
        for name in (
            "--icon",
            "--version-file",
            "--paths",
            "--distpath",
            "--workpath",
            "--specpath",
        )
    ]
    paths.append(args[-1])
    paths.append(option(args, "--add-data").partition(";")[0])
    for path in paths:
        assert Path(path).is_relative_to(ROOT), path


def test_the_committed_build_files_hold_no_absolute_path():
    drive_path = re.compile(r"[a-z]:[\\/]", re.IGNORECASE)
    names = ("build_program.py", "Build Program.bat", "packaging/entry.py")
    for name in names:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert not drive_path.search(text), name


def test_build_output_is_ignored_by_git():
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert "dist/" in lines
    assert "build/" in lines


def test_pyinstaller_is_a_development_dependency():
    with (ROOT / "pyproject.toml").open("rb") as handle:
        extras = tomllib.load(handle)["project"]["optional-dependencies"]
    assert "pyinstaller" in extras["dev"]


@pytest.mark.skipif(
    not os.environ.get("PCHEALTH_RUN_BUILD_TEST"),
    reason="a real build is slow; set PCHEALTH_RUN_BUILD_TEST to run it",
)
def test_a_real_build_produces_the_program():
    done = subprocess.run(
        [sys.executable, "-I", str(ROOT / "build_program.py")],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout[-500:] + done.stderr[-500:]
    program = bp.built_program(ROOT)
    assert program.is_file()
    _start_and_close(program)


WM_CLOSE = 0x0010


def _windows_of(pid: int) -> list[int]:
    """The visible top-level windows of process ``pid``."""
    import ctypes
    from ctypes import wintypes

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


def _start_and_close(program: Path) -> None:
    """Start the built program, close its window, and see it exit cleanly.

    The window is closed the way a person closes it (a close message to
    the window), so the program's own close path runs.
    """
    import ctypes

    child = subprocess.Popen(
        [str(program)], cwd=program.parent, env=_real_window_env()
    )
    try:
        deadline = time.monotonic() + 30
        windows: list[int] = []
        while time.monotonic() < deadline and not windows:
            assert child.poll() is None, "the program exited on its own"
            time.sleep(0.5)
            windows = _windows_of(child.pid)
        assert windows, "the program showed no window"
        for hwnd in windows:
            ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        assert child.wait(timeout=20) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
