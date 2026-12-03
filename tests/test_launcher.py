"""The double-click launcher, ``PC Health Check.bat``.

The tests run the launcher in a child process with closed input and a
time limit. Qt runs offscreen in the child (``conftest`` sets it in the
environment the child inherits), so no window is shown. Two variables
exist only for these tests: ``PCHEALTH_CLOSE_AFTER_SHOW`` closes the
window through its normal close path as soon as it is shown, and
``PCHEALTH_LAUNCHER_WAIT`` makes the launcher wait for the program so
its exit code can be read.
"""

import contextlib
import shutil
import subprocess
import time

import pytest
from pchealth.window import app

import build_program as bp
from test_start_route import ROOT, clean_env

LAUNCHER = "PC Health Check.bat"
LIMIT = 90
FIRST_COMMAND = "python -m venv .venv"
SECOND_COMMAND = '.venv\\Scripts\\python -m pip install -e ".[dev]"'

needs_venv = pytest.mark.skipif(
    not (ROOT / ".venv" / "Scripts" / "pythonw.exe").is_file(),
    reason="the project is not set up",
)


def run_launcher(path, cwd, **extra_env):
    env = clean_env()
    env.update(extra_env)
    return subprocess.run(
        ["cmd", "/c", str(path)],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=LIMIT,
    )


@contextlib.contextmanager
def venv_junction(folder):
    """Give ``folder`` the project's environment through a junction."""
    made = subprocess.run(
        [
            "cmd",
            "/c",
            "mklink",
            "/J",
            str(folder / ".venv"),
            str(ROOT / ".venv"),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert made.returncode == 0, made.stdout + made.stderr
    try:
        yield
    finally:
        # rmdir on a junction removes the link, never the target.
        subprocess.run(
            ["cmd", "/c", "rmdir", str(folder / ".venv")],
            capture_output=True,
            timeout=30,
        )


def test_the_launcher_file_exists_at_the_repository_root():
    assert (ROOT / LAUNCHER).is_file()


@needs_venv
def test_no_argument_starts_the_window_and_exits_zero_without_error():
    done = run_launcher(
        ROOT / LAUNCHER,
        ROOT,
        PCHEALTH_CLOSE_AFTER_SHOW="1",
        PCHEALTH_LAUNCHER_WAIT="1",
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == ""
    assert done.stderr.strip() == ""


@needs_venv
def test_it_works_from_another_folder_and_from_a_path_with_a_space(tmp_path):
    spaced = tmp_path / "my folder"
    spaced.mkdir()
    shutil.copy(ROOT / LAUNCHER, spaced / LAUNCHER)
    elsewhere = tmp_path / "somewhere else"
    elsewhere.mkdir()
    # A junction stands in for the environment, so the copy is a
    # repository root that has one and whose path contains a space.
    with venv_junction(spaced):
        done = run_launcher(
            spaced / LAUNCHER,
            elsewhere,
            PCHEALTH_CLOSE_AFTER_SHOW="1",
            PCHEALTH_LAUNCHER_WAIT="1",
        )
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip() == ""
    assert (ROOT / ".venv" / "Scripts" / "pythonw.exe").is_file()


def test_with_no_environment_it_prints_the_setup_message_and_does_not_hang(
    tmp_path,
):
    bare = tmp_path / "bare copy"
    bare.mkdir()
    shutil.copy(ROOT / LAUNCHER, bare / LAUNCHER)
    done = run_launcher(bare / LAUNCHER, tmp_path)
    assert done.returncode != 0
    assert FIRST_COMMAND in done.stdout
    assert SECOND_COMMAND in done.stdout
    assert done.stderr.strip() == ""


def test_the_launcher_sets_nothing_up_and_sends_nothing():
    text = (ROOT / LAUNCHER).read_text(encoding="ascii").lower()
    for word in ("reg add", "schtasks", "curl", "powershell", "setx"):
        assert word not in text


def test_close_after_show_closes_the_window_through_the_normal_path(
    qapp, monkeypatch
):
    monkeypatch.setenv(app.CLOSE_AFTER_SHOW_ENV, "1")
    seen = []

    def scanner(cancel):
        seen.append(cancel)
        raise RuntimeError("no scan is needed")

    assert app.run_window(scanner) == 0


def test_without_the_variable_the_window_is_not_closed_by_itself(
    qapp, monkeypatch
):
    monkeypatch.delenv(app.CLOSE_AFTER_SHOW_ENV, raising=False)
    assert app.close_after_show_requested() is False
    monkeypatch.setenv(app.CLOSE_AFTER_SHOW_ENV, "0")
    assert app.close_after_show_requested() is False
    monkeypatch.setenv(app.CLOSE_AFTER_SHOW_ENV, "1")
    assert app.close_after_show_requested() is True


DECOY = """
import pathlib, sys
pathlib.Path(__file__).with_name("decoy-ran").write_text("yes")
sys.exit(7)
"""


@needs_venv
def test_review_6_a_pchealth_py_in_the_callers_folder_is_never_run(tmp_path):
    caller = tmp_path / "downloads"
    caller.mkdir()
    (caller / "pchealth.py").write_text(DECOY, encoding="utf-8")
    (caller / "PySide6.py").write_text(DECOY, encoding="utf-8")
    done = run_launcher(
        ROOT / LAUNCHER,
        caller,
        PCHEALTH_CLOSE_AFTER_SHOW="1",
        PCHEALTH_LAUNCHER_WAIT="1",
    )
    assert not (caller / "decoy-ran").exists()
    assert done.returncode == 0, done.stdout + done.stderr


def test_both_interpreter_calls_run_in_isolated_mode():
    lines = (ROOT / LAUNCHER).read_text(encoding="ascii").splitlines()
    calls = [line for line in lines if '"%PY%"' in line or '"%PYW%"' in line]
    calls = [line for line in calls if not line.startswith("if ")]
    # The set-up test, the window, and the check of the built program.
    assert len(calls) == 3
    assert all(" -I " in line for line in calls), calls


# The launcher's routes run in a copy of the repository with stand-ins
# for both programs, so each test sees which one started and with what
# code.
#
# The built program is a copy of the environment's own windowless
# launcher, which runs Python without isolated mode. Python imports
# ``sitecustomize`` from PYTHONPATH when it starts, so this one marks its
# folder and exits with a code no real start returns. The launcher's own
# interpreter calls run in isolated mode and never see it.
#
# The source is a small environment made of the same launchers, whose
# site-packages hold a stand-in ``pchealth`` (it marks its folder and
# exits with its own code) and an empty ``PySide6``, so the launcher's
# set-up test passes and ``-m pchealth`` runs the stand-in.
BUILT_EXIT = 7
SOURCE_EXIT = 5
SETUP_EXIT = 1
BUILT_MARKER = """
import os, pathlib
pathlib.Path(__file__).with_name("built-ran").write_text("yes")
os._exit(7)
"""
SOURCE_MARKER = """
import os, pathlib
pathlib.Path(__file__).with_name("source-ran").write_text("yes")
os._exit(5)
"""
# Long enough for a program started without waiting to leave its mark.
MARK_LIMIT = 30


def make_bare_venv(copy, home):
    """An environment of the venv's own launchers, based on ``home``.

    With the real base Python it is an empty environment: the standard
    library works but pchealth and PySide6 are not there. With a folder
    that does not exist, its interpreter cannot start at all. Returns
    its site-packages folder.
    """
    scripts = copy / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe"):
        shutil.copy(ROOT / ".venv" / "Scripts" / name, scripts / name)
    (copy / ".venv" / "pyvenv.cfg").write_text(
        f"home = {home}\ninclude-system-site-packages = false\n",
        encoding="utf-8",
    )
    packages = copy / ".venv" / "Lib" / "site-packages"
    packages.mkdir(parents=True)
    return packages


def real_base_home():
    """The base Python folder the project's environment is made from."""
    for line in (ROOT / ".venv" / "pyvenv.cfg").read_text().splitlines():
        key, _equals, value = line.partition("=")
        if key.strip() == "home":
            return value.strip()
    raise AssertionError("the environment names no base Python")


def make_copy(tmp_path, build, venv):
    """A repository copy for one route; returns (copy, built, source).

    ``build`` is "current", "stale", "unstamped" or "none". ``venv`` is
    "source" (a working stand-in source), "bare" (Python with nothing
    installed), "broken" (a Python that cannot start) or "none".
    ``built`` and ``source`` are the files each stand-in writes when it
    runs.
    """
    copy = tmp_path / "copy with build"
    shutil.copytree(
        ROOT / "src" / "pchealth",
        copy / "src" / "pchealth",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (copy / "packaging").mkdir()
    shutil.copy(ROOT / bp.ENTRY, copy / bp.ENTRY)
    shutil.copy(ROOT / LAUNCHER, copy / LAUNCHER)
    shutil.copy(ROOT / "build_program.py", copy / "build_program.py")
    if build != "none":
        program = bp.built_program(copy)
        program.parent.mkdir(parents=True)
        shutil.copy(ROOT / ".venv" / "Scripts" / "pythonw.exe", program)
        shutil.copy(ROOT / ".venv" / "pyvenv.cfg", program.parent)
    if build == "current":
        bp.stamp_path(copy).write_text(bp.source_fingerprint(copy))
    elif build == "stale":
        bp.stamp_path(copy).write_text("0" * 64)
    marker = tmp_path / "marker"
    marker.mkdir()
    (marker / "sitecustomize.py").write_text(BUILT_MARKER, encoding="utf-8")
    source = None
    if venv == "broken":
        make_bare_venv(copy, tmp_path / "gone python")
    elif venv in ("bare", "source"):
        packages = make_bare_venv(copy, real_base_home())
        source = packages / "pchealth"
        if venv == "source":
            source.mkdir()
            (source / "__init__.py").write_text("", encoding="utf-8")
            (source / "__main__.py").write_text(
                SOURCE_MARKER, encoding="utf-8"
            )
            (packages / "PySide6").mkdir()
            (packages / "PySide6" / "__init__.py").write_text(
                "", encoding="utf-8"
            )
    source_ran = None if source is None else source / "source-ran"
    return copy, marker / "built-ran", source_ran


def run_copy(copy, built, wait):
    """Run the copy's launcher, waiting for the program or not."""
    extra = {"PYTHONPATH": str(built.parent)}
    if wait:
        extra["PCHEALTH_LAUNCHER_WAIT"] = "1"
    return run_launcher(copy / LAUNCHER, copy.parent, **extra)


def wait_for(path):
    """True once ``path`` exists, False after the time limit."""
    deadline = time.monotonic() + MARK_LIMIT
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.2)
    return False


# (build, environment, what starts); "setup" means the set-up message.
ROUTES = {
    "current build": ("current", "source", "built"),
    "stale build, source": ("stale", "source", "source"),
    "unstamped build, source": ("unstamped", "source", "source"),
    "stale build, source not set up": ("stale", "bare", "built"),
    "build, no Python": ("stale", "none", "built"),
    "build, Python cannot run": ("stale", "broken", "built"),
    "no build, source": ("none", "source", "source"),
    "no build, not set up": ("none", "none", "setup"),
}
WAITING_EXIT = {"built": BUILT_EXIT, "source": SOURCE_EXIT}


@needs_venv
@pytest.mark.parametrize(
    "wait", [True, False], ids=["waiting", "not waiting"]
)
@pytest.mark.parametrize("route", list(ROUTES))
def test_each_route_starts_its_program_with_the_right_exit_code(
    tmp_path, route, wait
):
    build, venv, starts = ROUTES[route]
    copy, built, source = make_copy(tmp_path, build, venv)
    done = run_copy(copy, built, wait)
    output = done.stdout + done.stderr
    if starts == "setup":
        assert done.returncode == SETUP_EXIT, output
        assert FIRST_COMMAND in done.stdout
        return
    expected = WAITING_EXIT[starts] if wait else 0
    assert done.returncode == expected, output
    assert done.stdout.strip() == "", output
    started = built if starts == "built" else source
    passed_over = source if starts == "built" else built
    assert wait_for(started), f"the {starts} program was not started"
    assert passed_over is None or not passed_over.exists()
