"""The installer script's driver, with a stand-in compiler and program.

No real build and no real compile happen here; ``test_real_installer.py``
runs both when asked to.
"""

import hashlib
from pathlib import Path

import pytest

import build_installer as bi
import build_program as bp
from streammedic import release_facts
from test_start_route import ROOT

# An invented tool folder: built from pieces, so no real one is named.
INVENTED_BASE = Path("Z:/") / "Invented" / "Tools"


def facts():
    return bi.read_installer_facts(ROOT)


def version():
    return facts().release.version


# --- the facts and the definitions ---------------------------------------


def test_the_installer_facts_come_from_the_one_definition():
    read = facts()
    assert read.release.display_name == release_facts.DISPLAY_NAME
    assert read.taskbar_id == release_facts.TASKBAR_ID
    assert read.installer_id == release_facts.INSTALLER_ID
    assert read.mutex_name == release_facts.MUTEX_NAME


def test_every_fact_and_the_source_folder_is_a_definition(tmp_path):
    read = facts()
    source = tmp_path / "program"
    assets = ROOT / "src" / "streammedic" / "assets"
    assert bi.definitions(read, ROOT, source) == [
        f"/DReleaseVersion={read.release.version}",
        f"/DDisplayName={read.release.display_name}",
        f"/DTaskbarId={read.taskbar_id}",
        f"/DInstallerId={read.installer_id}",
        f"/DMutexName={read.mutex_name}",
        f"/DSourceFolder={source}",
        f"/DSetupIcon={assets / 'streammedic.ico'}",
        f"/DWizardLogo={assets / 'logo-256.png'}",
        f"/DWizardPicture={assets / 'wizard-image.png'}",
    ]


def test_the_logo_files_are_the_programs_own_and_exist():
    from streammedic.assets import logo
    from streammedic.window import app

    assert ROOT / bi.SETUP_ICON == app.ICON_PATH
    assert ROOT / bi.WIZARD_LOGO == logo.PREVIEW_PATH
    assert (ROOT / bi.SETUP_ICON).is_file()
    assert (ROOT / bi.WIZARD_LOGO).is_file()
    assert ROOT / bi.WIZARD_PICTURE == logo.WIZARD_PATH
    assert (ROOT / bi.WIZARD_PICTURE).is_file()


def test_the_installer_is_named_from_the_display_name_and_version():
    assert bi.installer_name(facts().release) == (
        f"StreamMedic-Setup-{version()}.exe"
    )


def test_the_command_names_the_output_folder_file_and_script(tmp_path):
    compiler = INVENTED_BASE / bi.COMPILER
    command = bi.compiler_command(
        compiler, ROOT, facts(), tmp_path / "program", tmp_path / "out"
    )
    assert command[0] == str(compiler)
    assert f"/O{tmp_path / 'out'}" in command
    assert f"/FStreamMedic-Setup-{version()}" in command
    assert command[-1] == str(ROOT / "packaging" / "installer.iss")


# --- finding the compiler -------------------------------------------------


def no_path(*_args, **_kwargs):
    return None


def plant_compiler(base: Path, folder: Path) -> Path:
    compiler = base / folder / bi.COMPILER
    compiler.parent.mkdir(parents=True)
    compiler.write_bytes(b"stand-in")
    return compiler


def test_the_compiler_on_the_path_comes_first(tmp_path):
    on_path = str(INVENTED_BASE / bi.COMPILER)
    plant_compiler(tmp_path, Path("Inno Setup 6"))
    env = {"PATH": "x", "ProgramFiles": str(tmp_path)}
    assert bi.find_compiler(env, lambda *a, **k: on_path) == Path(on_path)


def test_the_path_lookup_uses_the_given_path():
    seen = {}

    def which(name, path=None):
        seen["name"], seen["path"] = name, path
        return None

    bi.find_compiler({"PATH": "invented-path"}, which)
    assert seen == {"name": "ISCC.exe", "path": "invented-path"}


@pytest.mark.parametrize(
    "variable, folder",
    [
        ("ProgramFiles(x86)", Path("Inno Setup 6")),
        ("ProgramFiles", Path("Inno Setup 6")),
        ("LOCALAPPDATA", Path("Programs") / "Inno Setup 6"),
    ],
)
def test_the_compiler_is_found_in_each_standard_folder(
    tmp_path, variable, folder
):
    compiler = plant_compiler(tmp_path, folder)
    assert bi.find_compiler({variable: str(tmp_path)}, no_path) == compiler


def test_no_compiler_anywhere_is_none(tmp_path):
    env = {
        "PATH": "",
        "ProgramFiles(x86)": str(tmp_path / "a"),
        "ProgramFiles": str(tmp_path / "b"),
        "LOCALAPPDATA": str(tmp_path / "c"),
    }
    assert bi.find_compiler(env, no_path) is None
    assert bi.find_compiler({}, no_path) is None


# --- the three failures and the success, with stand-ins -----------------


def stand_in_program(root, dist, work, release):
    """Make a tiny program folder where the real build would."""
    program = bp.built_program(dist, release.display_name)
    program.parent.mkdir(parents=True)
    program.write_bytes(b"stand-in program")
    return program


def compiler_writing(content: bytes | None, code: int = 0):
    """A stand-in compiler that writes ``/O``\\``/F``.exe and exits."""
    calls = []

    def run(command):
        calls.append(list(command))
        output = next(a[2:] for a in command if a.startswith("/O"))
        stem = next(a[2:] for a in command if a.startswith("/F"))
        if content is not None:
            (Path(output) / f"{stem}.exe").write_bytes(content)
        return code

    run.calls = calls
    return run


def run_build(tmp_path, runner, locate=lambda: INVENTED_BASE / "ISCC.exe"):
    return bi.build_installer(
        ROOT,
        tmp_path / "out",
        tmp_path / "work",
        locate=locate,
        make_program=stand_in_program,
        runner=runner,
    )


def test_a_missing_compiler_stops_before_the_build(tmp_path, capsys):
    def must_not_build(*_args):
        raise AssertionError("the program was built without a compiler")

    code = bi.build_installer(
        ROOT,
        tmp_path / "out",
        tmp_path / "work",
        locate=lambda: None,
        make_program=must_not_build,
        runner=compiler_writing(b"x"),
    )
    assert code == 1
    assert capsys.readouterr().out.strip() == bi.NO_COMPILER


def test_a_failed_compile_says_so_with_its_exit_code(tmp_path, capsys):
    code = run_build(tmp_path, compiler_writing(None, code=2))
    assert code == 1
    assert capsys.readouterr().out.strip() == bi.COMPILE_FAILED.format(code=2)


def test_a_missing_installer_after_success_says_so(tmp_path, capsys):
    code = run_build(tmp_path, compiler_writing(None))
    assert code == 1
    expected = (
        tmp_path / "out" / "installer" / bi.installer_name(facts().release)
    )
    assert capsys.readouterr().out.strip() == bi.NO_INSTALLER.format(
        installer=expected
    )


def test_the_three_failure_sentences_differ():
    sentences = {bi.NO_COMPILER, bi.COMPILE_FAILED, bi.NO_INSTALLER}
    assert len(sentences) == 3


def test_success_writes_the_checksum_and_prints_the_digest(tmp_path, capsys):
    content = b"stand-in installer"
    runner = compiler_writing(content)
    assert run_build(tmp_path, runner) == 0
    name = bi.installer_name(facts().release)
    installer = tmp_path / "out" / "installer" / name
    digest = hashlib.sha256(content).hexdigest()
    checksum = installer.with_name(name + ".sha256")
    assert checksum.read_text(encoding="ascii") == f"{digest}  {name}\n"
    assert f"SHA-256: {digest}" in capsys.readouterr().out
    # The compiler packaged the program folder the build made.
    source = bp.program_folder(tmp_path / "out", facts().release.display_name)
    assert f"/DSourceFolder={source}" in runner.calls[0]


def test_the_output_folder_is_emptied_first(tmp_path):
    left_over = tmp_path / "out" / "installer" / "old-installer.exe"
    left_over.parent.mkdir(parents=True)
    left_over.write_bytes(b"old")
    assert run_build(tmp_path, compiler_writing(b"new")) == 0
    assert not left_over.exists()
    names = sorted(p.name for p in left_over.parent.iterdir())
    name = bi.installer_name(facts().release)
    assert names == [name, name + ".sha256"]


def test_a_left_over_installer_cannot_pass_a_failed_compile(tmp_path):
    name = bi.installer_name(facts().release)
    old = tmp_path / "out" / "installer" / name
    old.parent.mkdir(parents=True)
    old.write_bytes(b"from an earlier run")
    assert run_build(tmp_path, compiler_writing(None)) == 1
    assert not old.exists()


def test_relative_folders_are_made_absolute(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = compiler_writing(b"x")
    code = bi.build_installer(
        ROOT,
        Path("rel-out"),
        Path("rel-work"),
        locate=lambda: INVENTED_BASE / "ISCC.exe",
        make_program=stand_in_program,
        runner=runner,
    )
    assert code == 0
    output = next(a[2:] for a in runner.calls[0] if a.startswith("/O"))
    assert Path(output) == tmp_path / "rel-out" / "installer"


def test_help_exits_cleanly(capsys):
    assert bi.main(["--help"]) == 0
    assert "--dist" in capsys.readouterr().out


def test_an_unknown_option_is_a_usage_error():
    assert bi.main(["--invented"]) == bp.USAGE_ERROR
