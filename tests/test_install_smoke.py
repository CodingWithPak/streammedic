"""The install smoke script, run against a stand-in for the machine.

Nothing here installs anything: ``FakeSystem`` keeps a pretend file
system and registry in memory, and each test breaks one thing in it.
"""

import dataclasses
import io
import re
import sys
import tempfile
from pathlib import Path

import pytest
from builders import ok

import install_smoke as smoke
from streammedic import __main__ as entry
from streammedic import release_facts, scan
from test_start_route import ROOT

FACTS = smoke.read_facts()
# Made-up places under the temporary folder; nothing is created there.
BASE = Path(tempfile.gettempdir()).resolve() / "install-smoke-stand-in"
PLACES = smoke.Places(
    program_folder=BASE / "Programs" / "App",
    start_menu_link=BASE / "Start" / "App.lnk",
    desktop_link=BASE / "Desktop" / "App.lnk",
    program_name="App.exe",
)
INSTALLER = BASE / "download" / "setup.exe"
CHECK_NAMES = tuple(check.name for check in scan.CHECKS)


def program_text(ran, total, names=CHECK_NAMES):
    """Text-mode output: the verdict line, then one heading per check."""
    lines = [f"Verdict: Green. Nothing needs attention. {ran} of {total}"]
    lines[0] += " checks ran."
    lines += [f"{name}: Nothing to report." for name in names]
    return "\n".join(lines) + "\n"


GOOD_TEXT = program_text(len(CHECK_NAMES), len(CHECK_NAMES))


class FakeSystem(smoke.System):
    """A pretend machine. Each flag below breaks one part of it."""

    def __init__(self, **faults):
        self.files = {INSTALLER}
        self.entry = None
        self.calls = []
        self.now = 0.0
        self.faults = faults
        self.copied = []
        # Seconds the uninstaller needs after it has returned.
        self.late_delete = faults.get("late_delete", 0)
        self.removal_due = None

    def fault(self, name):
        return self.faults.get(name)

    # --- the System interface
    def run(self, args, timeout, output_path=None):
        program = Path(args[0])
        self.calls.append((program, list(args[1:]), timeout))
        if program == INSTALLER:
            return self.install()
        if program == PLACES.program:
            return self.start(output_path)
        if program == PLACES.uninstaller():
            return self.uninstall()
        raise AssertionError(f"unexpected program {program}")

    def install(self):
        if self.fault("install_hangs"):
            raise TimeoutError("setup")
        if self.fault("install_code"):
            return self.fault("install_code")
        skip = self.fault("skip") or ()
        for path in (
            PLACES.program_folder,
            PLACES.program,
            PLACES.uninstaller(),
            PLACES.start_menu_link,
            PLACES.desktop_link,
        ):
            if path not in skip:
                self.files.add(path)
        if "entry" not in skip:
            self.entry = {
                "DisplayName": FACTS.display_name,
                "DisplayVersion": self.fault("version") or FACTS.version,
            }
            if self.fault("name"):
                self.entry["DisplayName"] = self.fault("name")
        return 0

    def start(self, output_path):
        if self.fault("start_hangs"):
            raise TimeoutError("app")
        Path(output_path).write_text(
            self.fault("text") or GOOD_TEXT, encoding="utf-8"
        )
        return self.fault("start_code") or 0

    def uninstall(self):
        if self.fault("uninstall_hangs"):
            raise TimeoutError("unins")
        if self.fault("uninstall_code"):
            return self.fault("uninstall_code")
        if self.late_delete:
            self.removal_due = self.now + self.late_delete
        else:
            self.remove()
        return 0

    def remove(self):
        keep = self.fault("keep") or ()
        for path in list(self.files):
            if path != INSTALLER and path not in keep:
                self.files.discard(path)
        if "entry" not in keep:
            self.entry = None

    def settle(self):
        if self.removal_due is not None and self.now >= self.removal_due:
            self.removal_due = None
            self.remove()

    def exists(self, path):
        self.settle()
        return Path(path) in self.files

    def entry_values(self, key):
        self.settle()
        assert key == FACTS.entry_key
        return self.entry

    def copy_tree(self, source, target):
        if self.fault("copy_fails"):
            raise OSError("disk full")
        self.copied.append((source, target))
        self.files.add(Path(target))

    def read_text(self, path):
        return Path(path).read_text(encoding="utf-8")

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now


@pytest.fixture(autouse=True)
def scratch_folder(tmp_path, monkeypatch):
    """main() makes a work folder; keep it inside the test's own folder."""
    monkeypatch.setattr(smoke.tempfile, "tempdir", str(tmp_path))


def run_steps(tmp_path, kept=None, **faults):
    system = FakeSystem(**faults)
    said = []
    smoke.smoke(
        system, PLACES, FACTS, INSTALLER, tmp_path, kept, say=said.append
    )
    return system, said


def failure(tmp_path, **faults):
    with pytest.raises(smoke.SmokeFailure) as caught:
        run_steps(tmp_path, **faults)
    return str(caught.value)


# --- the facts come from the project's own files ---------------------------


def test_the_facts_are_the_projects_not_typed_here():
    assert FACTS.display_name == release_facts.DISPLAY_NAME
    assert FACTS.installer_id == release_facts.INSTALLER_ID
    assert FACTS.entry_key.endswith(release_facts.INSTALLER_ID + "_is1")
    assert FACTS.entry_key.startswith(
        r"Software\Microsoft\Windows\CurrentVersion\Uninstall" "\\"
    )
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{FACTS.version}"' in pyproject
    source = (ROOT / "install_smoke.py").read_text(encoding="utf-8")
    for fact in (FACTS.installer_id, FACTS.display_name, FACTS.version):
        assert fact not in source, fact


def test_the_checks_are_read_from_the_checkout_not_typed_here():
    assert FACTS.check_names == CHECK_NAMES
    source = (ROOT / "install_smoke.py").read_text(encoding="utf-8")
    for name in CHECK_NAMES:
        assert repr(name) not in source and f'"{name}"' not in source
    count = len(CHECK_NAMES)
    assert f"{count} of {count}" not in source


# --- the happy path -------------------------------------------------------


def test_a_good_install_and_uninstall_passes_every_step(tmp_path):
    system, said = run_steps(tmp_path)
    assert len(said) == 5 and all(line.startswith("ok:") for line in said)
    assert system.entry is None
    assert system.files == {INSTALLER}


def test_the_installer_runs_silently_with_a_log_and_no_restart(tmp_path):
    system, _ = run_steps(tmp_path)
    program, flags, _limit = system.calls[0]
    assert program == INSTALLER
    assert flags[:3] == ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    assert re.fullmatch(r"/LOG=.+install\.log", flags[3])


def test_the_program_is_started_in_text_mode_with_a_time_limit(tmp_path):
    system, _ = run_steps(tmp_path)
    program, flags, limit = system.calls[1]
    assert program == PLACES.program and flags == ["--text"]
    assert 0 < limit <= 300


def test_the_uninstaller_runs_silently(tmp_path):
    system, _ = run_steps(tmp_path)
    program, flags, _limit = system.calls[2]
    assert program == PLACES.uninstaller()
    assert flags[:2] == ["/VERYSILENT", "/SUPPRESSMSGBOXES"]


def test_the_folder_is_copied_after_the_install_and_before_anything_runs(
    tmp_path,
):
    target = tmp_path / "kept"
    system, said = run_steps(tmp_path, kept=target)
    assert system.copied == [(PLACES.program_folder, target)]
    # Copied before the program was started and before the uninstall.
    order = [line for line in said if "copied" in line or "text mode" in line]
    assert "copied" in order[0] and "text mode" in order[1]


def test_no_copy_is_made_without_a_keep_folder(tmp_path):
    system, _ = run_steps(tmp_path)
    assert system.copied == []


def test_the_uninstaller_may_finish_after_it_returned(tmp_path):
    system, _ = run_steps(tmp_path, late_delete=30)
    assert system.entry is None
    assert system.now >= 30


# --- one sentence for each failure ---------------------------------------


def test_an_earlier_install_stops_the_run_before_anything_is_run(tmp_path):
    system = FakeSystem()
    system.entry = {"DisplayVersion": "0.0.1"}
    with pytest.raises(smoke.SmokeFailure, match="not clean"):
        smoke.smoke(system, PLACES, FACTS, INSTALLER, tmp_path, say=print)
    assert system.calls == []


def test_a_hanging_installer_is_stopped_with_a_sentence(tmp_path):
    assert "did not finish" in failure(tmp_path, install_hangs=True)


def test_an_installer_exit_code_other_than_0_fails(tmp_path):
    assert "exit code 5, not 0" in failure(tmp_path, install_code=5)


@pytest.mark.parametrize(
    "missing, words",
    [
        (PLACES.program_folder, "program folder"),
        (PLACES.program, "program file"),
        (PLACES.uninstaller(), "uninstaller"),
        (PLACES.start_menu_link, "Start menu shortcut"),
        (PLACES.desktop_link, "Desktop shortcut"),
        ("entry", "no uninstall entry"),
    ],
)
def test_each_missing_trace_of_the_install_has_its_own_sentence(
    tmp_path, missing, words
):
    sentence = failure(tmp_path, skip=(missing,))
    assert words in sentence


def test_a_wrong_version_in_the_entry_names_both_versions(tmp_path):
    sentence = failure(tmp_path, version="9.9.9")
    assert "9.9.9" in sentence and FACTS.version in sentence


def test_a_wrong_display_name_in_the_entry_fails(tmp_path):
    assert "is named" in failure(tmp_path, name="Something Else")


def test_a_failed_copy_fails_with_the_reason(tmp_path):
    system = FakeSystem(copy_fails=True)
    with pytest.raises(smoke.SmokeFailure, match="disk full"):
        smoke.smoke(
            system,
            PLACES,
            FACTS,
            INSTALLER,
            tmp_path,
            tmp_path / "k",
            say=print,
        )


def test_a_hanging_program_is_stopped_with_a_sentence(tmp_path):
    assert "did not finish" in failure(tmp_path, start_hangs=True)


def test_a_program_exit_code_other_than_0_fails(tmp_path):
    assert "exit code 3" in failure(tmp_path, start_code=3)


def test_output_without_the_checks_ran_line_fails(tmp_path):
    assert "no 'checks ran' line" in failure(tmp_path, text="hello\n")


def test_fewer_checks_run_than_planned_fails(tmp_path):
    assert "3 of 4" in failure(tmp_path, text="3 of 4 checks ran\n")


@pytest.mark.parametrize("count", [0, len(CHECK_NAMES) - 1])
def test_all_ran_of_another_number_of_checks_fails(tmp_path, count):
    said = failure(tmp_path, text=program_text(count, count))
    assert f"{count} of {count}" in said
    assert f"has {len(CHECK_NAMES)} checks" in said


@pytest.mark.parametrize("missing", CHECK_NAMES)
def test_output_without_one_checks_heading_fails_and_names_it(
    tmp_path, missing
):
    names = [name for name in CHECK_NAMES if name != missing]
    count = len(CHECK_NAMES)
    said = failure(tmp_path, text=program_text(count, count, names))
    assert repr(missing) in said


def test_the_programs_own_text_mode_output_passes(tmp_path):
    # The text mode itself, with stand-in answers for each real check,
    # so the check above is held to what the program really prints.
    out = io.StringIO()
    checks = tuple(
        dataclasses.replace(check, collect=lambda runner: ok([]))
        for check in scan.CHECKS
    )
    assert entry.main(["--text"], out, checks=checks) == 0
    run_steps(tmp_path, text=out.getvalue())


def test_a_heading_inside_another_line_is_not_a_heading(tmp_path):
    count = len(CHECK_NAMES)
    text = program_text(count, count, CHECK_NAMES[1:])
    text += f"  Note: see {CHECK_NAMES[0]}: later\n"
    assert repr(CHECK_NAMES[0]) in failure(tmp_path, text=text)


def test_a_hanging_uninstaller_is_stopped_with_a_sentence(tmp_path):
    assert "did not return" in failure(tmp_path, uninstall_hangs=True)


def test_an_uninstaller_exit_code_other_than_0_fails(tmp_path):
    assert "exit code 2, not 0" in failure(tmp_path, uninstall_code=2)


@pytest.mark.parametrize(
    "stays, words",
    [
        (PLACES.program_folder, "program folder"),
        (PLACES.start_menu_link, "shortcut"),
        (PLACES.desktop_link, "shortcut"),
        ("entry", "uninstall entry"),
    ],
)
def test_anything_left_after_the_uninstall_fails_and_names_it(
    tmp_path, stays, words
):
    sentence = failure(tmp_path, keep=(stays,))
    assert "still there" in sentence and words in sentence


# --- the guard and the command line --------------------------------------


def test_without_the_variable_nothing_is_touched(capsys):
    system = FakeSystem()
    assert smoke.main([str(INSTALLER)], system, PLACES, environ={}) == 1
    said = capsys.readouterr().out
    assert smoke.GUARD in said and "throwaway" in said
    assert system.calls == []


@pytest.mark.parametrize("value", ["", "0", "true", "yes", " 1"])
def test_only_the_exact_value_1_unlocks_it(value, capsys):
    system = FakeSystem()
    environ = {smoke.GUARD: value}
    assert smoke.main([str(INSTALLER)], system, PLACES, environ) == 1
    assert system.calls == []


def test_the_guard_sentence_says_why():
    assert "installs" in smoke.REFUSAL and "own PC" in smoke.REFUSAL


def test_main_prints_the_failure_sentence_and_returns_1(capsys, tmp_path):
    system = FakeSystem(install_code=7)
    environ = {smoke.GUARD: "1"}
    code = smoke.main([str(INSTALLER)], system, PLACES, environ)
    assert code == 1
    assert "FAILED: The installer ended with exit code 7" in (
        capsys.readouterr().out
    )


def test_main_passes_on_a_good_run(capsys):
    system = FakeSystem()
    environ = {smoke.GUARD: "1"}
    assert smoke.main([str(INSTALLER)], system, PLACES, environ) == 0
    assert "passed" in capsys.readouterr().out


def test_a_missing_installer_file_is_a_sentence_not_a_traceback(capsys):
    system = FakeSystem()
    system.files.clear()
    environ = {smoke.GUARD: "1"}
    assert smoke.main([str(INSTALLER)], system, PLACES, environ) == 1
    assert "does not exist" in capsys.readouterr().out


def test_the_script_uses_only_the_standard_library():
    tree = (ROOT / "install_smoke.py").read_text(encoding="utf-8")
    names = set(re.findall(r"^(?:import|from) (\w+)", tree, re.MULTILINE))
    allowed = set(sys.stdlib_module_names) | {"release_tag"}
    assert names <= allowed, names - allowed


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_the_real_shell_folders_are_found_without_installing_anything():
    programs = smoke.known_folder(smoke.PROGRAMS_FOLDER_ID)
    desktop = smoke.known_folder(smoke.DESKTOP_FOLDER_ID)
    assert programs.name == "Programs" and programs.is_dir()
    assert desktop.is_dir()
