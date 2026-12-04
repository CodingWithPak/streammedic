"""The build script: its settings and its failures, without a build.

A real build takes a while, so the one test that runs it is skipped
unless ``STREAMMEDIC_RUN_BUILD_TEST`` is set (see ``test_real_build.py``).
"""

import re
import shutil
import tomllib
from pathlib import Path

import pytest

import build_program as bp
from buildtools import facts
from test_start_route import ROOT

NAME = "StreamMedic"


def option(args, name):
    return args[args.index(name) + 1]


def args_for(tmp_path):
    return bp.arguments(ROOT, tmp_path / "out", tmp_path / "work", NAME)


def release_facts():
    return facts.read_facts(ROOT)


def test_the_program_is_windowed_one_folder_and_named(tmp_path):
    args = args_for(tmp_path)
    assert "--windowed" in args
    assert "--onedir" in args
    assert "--onefile" not in args
    assert option(args, "--name") == NAME
    assert bp.built_program(tmp_path, NAME) == (
        tmp_path / NAME / f"{NAME}.exe"
    )


def test_the_name_comes_from_the_release_facts():
    from streammedic import release_facts as source

    assert release_facts().display_name == source.DISPLAY_NAME


def test_the_icon_is_the_projects_own_and_exists(tmp_path):
    icon = Path(option(args_for(tmp_path), "--icon"))
    assert icon == ROOT / "src" / "streammedic" / "assets" / "streammedic.ico"
    assert icon.is_file()


def test_the_icon_is_shipped_where_the_window_looks_for_it(tmp_path):
    from streammedic.window import app

    source, _semicolon, folder = option(
        args_for(tmp_path), "--add-data"
    ).partition(";")
    assert Path(source) == app.ICON_PATH
    # The window reads <package folder>/assets/<name>; inside the program
    # the package folder is "streammedic", so the data goes to
    # streammedic/assets.
    assert Path(folder) == Path("streammedic") / app.ICON_PATH.parent.name


def test_outputs_go_where_they_are_asked_to(tmp_path):
    args = args_for(tmp_path)
    assert Path(option(args, "--distpath")) == tmp_path / "out"
    work = tmp_path / "work" / NAME
    assert Path(option(args, "--workpath")) == work
    assert Path(option(args, "--specpath")) == work
    assert Path(option(args, "--version-file")).parent == work


def test_the_default_folders_are_ignored_by_git():
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert f"{bp.DIST.as_posix()}/" in lines
    assert f"{bp.WORK.as_posix()}/" in lines


def test_the_entry_point_runs_the_same_start_as_the_interpreter():
    text = (ROOT / bp.ENTRY).read_text(encoding="utf-8")
    assert "from streammedic.__main__ import start" in text
    assert "sys.exit(start())" in text


def test_the_committed_build_files_hold_no_absolute_path():
    # A drive letter, not the end of "https:".
    drive_path = re.compile(r"(?<![a-z])[a-z]:[\\/]", re.IGNORECASE)
    names = ["build_program.py", "packaging/entry.py"]
    names += [p.relative_to(ROOT) for p in (ROOT / "buildtools").glob("*.py")]
    for name in names:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert not drive_path.search(text), name


def test_pyinstaller_is_a_development_dependency():
    with (ROOT / "pyproject.toml").open("rb") as handle:
        extras = tomllib.load(handle)["project"]["optional-dependencies"]
    assert "pyinstaller" in extras["dev"]


# --- the version ---------------------------------------------------------


def test_the_version_is_read_from_pyproject():
    with (ROOT / "pyproject.toml").open("rb") as handle:
        typed = tomllib.load(handle)["project"]["version"]
    found = release_facts()
    assert found.version == typed
    assert found.windows_version == (*map(int, typed.split(".")), 0)


@pytest.mark.parametrize(
    "version, expected",
    [("7.3.5", (7, 3, 5, 0)), ("12.0.65535", (12, 0, 65535, 0))],
)
def test_three_numbers_become_four(version, expected):
    assert facts.windows_version(version) == expected


@pytest.mark.parametrize("version", ["7.3", "7.3.5.0", "v7.3.5", "1.2.70000"])
def test_a_version_windows_cannot_hold_is_refused(version):
    with pytest.raises(facts.VersionError):
        facts.windows_version(version)


def test_the_version_details_name_the_product():
    text = facts.version_resource(release_facts())
    assert f"StringStruct('FileDescription', '{NAME}')" in text
    assert f"StringStruct('ProductName', '{NAME}')" in text
    assert f"StringStruct('OriginalFilename', '{NAME}.exe')" in text


def test_the_version_text_is_what_pyinstaller_can_read():
    from PyInstaller.utils.win32 import versioninfo

    names = {k: getattr(versioninfo, k) for k in dir(versioninfo)}
    found = release_facts()
    info = eval(facts.version_resource(found), names)  # noqa: S307
    assert info.ffi.fileVersionMS == (
        found.windows_version[0] << 16 | found.windows_version[1]
    )
    assert info.kids[0].kids[0].kids


# --- fresh outputs and the three failures -------------------------------


def fake_pyinstaller(code=0, make_program=True):
    """A stand-in for PyInstaller that records what it saw."""
    seen = {}

    def run(args):
        dist = Path(option(args, "--distpath"))
        folder = dist / option(args, "--name")
        seen["folder existed"] = folder.exists()
        if make_program:
            folder.mkdir(parents=True)
            (folder / f"{option(args, '--name')}.exe").write_bytes(b"MZ")
        return code

    return run, seen


def test_old_output_and_work_folders_are_removed_first(tmp_path):
    dist, work = tmp_path / "out", tmp_path / "work"
    planted = [dist / NAME / "left-over.txt", work / NAME / "old.toc"]
    for path in planted:
        path.parent.mkdir(parents=True)
        path.write_text("old")
    other = dist / "someone-else.txt"
    other.write_text("not ours")
    runner, seen = fake_pyinstaller()
    program = bp.make_program(ROOT, dist, work, release_facts(), runner)
    assert seen["folder existed"] is False
    assert program.is_file()
    assert not any(path.exists() for path in planted)
    # Only the program's own folders are removed, never their parents.
    assert other.read_text() == "not ours"


def test_a_failing_pyinstaller_stops_the_build_with_its_sentence(tmp_path):
    runner, _seen = fake_pyinstaller(code=1, make_program=False)
    with pytest.raises(bp.BuildError) as stopped:
        bp.make_program(
            ROOT, tmp_path / "out", tmp_path / "w", release_facts(), runner
        )
    assert str(stopped.value) == bp.TOOL_FAILED.format(code=1)


def test_success_without_the_program_is_its_own_error(tmp_path):
    runner, _seen = fake_pyinstaller(code=0, make_program=False)
    with pytest.raises(bp.BuildError) as stopped:
        bp.make_program(
            ROOT, tmp_path / "out", tmp_path / "w", release_facts(), runner
        )
    program = bp.built_program(tmp_path / "out", NAME)
    assert str(stopped.value) == bp.NO_OUTPUT.format(program=program)


def test_an_old_folder_that_cannot_be_removed_stops_the_build(
    tmp_path, monkeypatch
):
    (tmp_path / "out" / NAME).mkdir(parents=True)

    def locked(path):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(shutil, "rmtree", locked)
    runner, seen = fake_pyinstaller()
    with pytest.raises(bp.BuildError) as stopped:
        bp.make_program(
            ROOT, tmp_path / "out", tmp_path / "w", release_facts(), runner
        )
    assert str(stopped.value) == bp.REMOVE_FAILED.format(
        what="output",
        folder=tmp_path / "out" / NAME,
        reason="Access is denied",
    )
    assert seen == {}  # PyInstaller never ran


def test_a_stopped_build_prints_its_sentence_and_returns_one(
    tmp_path, monkeypatch, capsys
):
    def refuse(*_args, **_kwargs):
        raise bp.BuildError("The build stopped: invented reason.")

    monkeypatch.setattr(bp, "make_program", refuse)
    assert bp.build(ROOT, tmp_path / "out", tmp_path / "work") == 1
    assert capsys.readouterr().out == "The build stopped: invented reason.\n"


def test_an_unknown_option_is_a_usage_error():
    assert bp.main(["--check"]) == bp.USAGE_ERROR
