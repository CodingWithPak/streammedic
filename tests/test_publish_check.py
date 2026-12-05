"""The pre-publish check: which scanner findings it accepts, and when.

Most tests run the command as the owner does, in a child process, with a
stand-in leak scanner and a stand-in Qt package put on ``PYTHONPATH``.
The stand-in scanner prints, for each folder name, the lines a test
gives it, in the real scanner's format. The stand-in package directory
comes before the project's own ``site-packages``, so the command finds
the stand-in PySide6 and shiboken6 first, as Python's import would.
"""

import base64
import hashlib
import json
import os
import subprocess
import sys

import pytest
from pathlib import Path

import publish_check
from test_start_route import ROOT

SCRIPT = ROOT / "publish_check.py"
PINS = publish_check.read_pins(ROOT)
ESSENTIALS = "pyside6-essentials"
MASKED_HOME = '"C:\\Users\\******"'
PERSONAL = '"[personal]"'
HOME_DETAIL = "user folder path in raw bytes (utf-16-le)"
PERSONAL_DETAIL = "personal term in raw bytes (utf-8)"
# The six Qt files of the first release that held findings, with the
# number of home-folder-path and personal-list findings each had.
QT_FILES = {
    "Qt6Core.dll": (1, 1),
    "Qt6Gui.dll": (1, 2),
    "Qt6Widgets.dll": (3, 0),
    "plugins/platforms/qwindows.dll": (1, 0),
    "plugins/platforms/qoffscreen.dll": (1, 0),
    "plugins/imageformats/qico.dll": (1, 0),
}
LOG_FINDINGS = 100
BACKSLASH = "\\"
OTHER_ACCOUNT = "someoneelse"


def home_path(account):
    return BACKSLASH.join(["C:", "Users", account, "AppData", "Local"])


def finding(path, check="path.user_home", text=MASKED_HOME, detail=None):
    """One finding line exactly as the real scanner prints it."""
    if detail is None:
        detail = HOME_DETAIL if check == "path.user_home" else PERSONAL_DETAIL
    return f"  {path}  {check}  {text}  ({detail})  [id 0123456789abcdef]"


def report(lines, raw_only=("unins000.dat",)):
    """The real scanner's whole report for these finding lines."""
    out = [f"leakguard: BLOCKED - {len(lines)} finding(s). "]
    for line in lines:
        out += [line, "      fix: write the path with %USERPROFILE%"]
    out.append(
        "To accept a false alarm, add its id and a written reason as one"
        " line in .leakguard-baseline."
    )
    if raw_only:
        out.append(
            f"Not inspected, or search cut short ({len(raw_only)} file(s);"
            " raw bytes were searched for personal terms and home paths):"
        )
        out += [f"  {name}" for name in raw_only]
    return "\n".join(out) + "\n"


CLEAN = "leakguard: clean - scanned 2 file(s).\n"

# The stand-in scanner's own modules, which the command reads to learn
# where the scanner keeps its machine settings and personal list.
STANDIN_MODULES = {
    "personal_list.py": """
import os
from pathlib import Path
ENV_VAR = "L2GUARD_PERSONAL"
def list_path():
    if os.environ.get(ENV_VAR):
        return Path(os.environ[ENV_VAR])
    return Path(os.environ["USERPROFILE"]) / "standin-list.txt"
""",
    "settings.py": """
import os
from pathlib import Path
MACHINE_FILE = "settings.toml"
def leakguard_home():
    return Path(os.environ["USERPROFILE"]) / ".leakguard"
""",
}
CUT_SHORT = " (home-path search stopped after 100 matches)"

STANDIN_MAIN = """
import json, os, sys
from pathlib import Path
here = Path(__file__).parent
answers = json.loads((here / "answers.json").read_text())
folder = Path(sys.argv[sys.argv.index("--tree") + 1]).name
answer = answers.get(folder, {"out": "", "code": 0})
seen = {
    "argv": sys.argv[1:],
    "cwd": os.getcwd(),
    "cwd_files": os.listdir(os.getcwd()),
    "home": os.environ.get("USERPROFILE"),
    "home_files": os.listdir(os.environ["USERPROFILE"]),
    "personal": os.environ.get("L2GUARD_PERSONAL"),
}
(here / f"seen-{folder}.json").write_text(json.dumps(seen))
sys.stdout.write(answer["out"])
sys.exit(answer["code"])
"""


def record_hash(data):
    digest = hashlib.sha256(data).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def write_distribution(site, name, version, files):
    """A stand-in installed package: its files and its dist-info."""
    info = site / f"{name}-{version}.dist-info"
    info.mkdir(parents=True, exist_ok=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
    )
    rows = []
    for relative, data in files.items():
        target = site / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        rows.append(f"{relative},sha256={record_hash(data)},{len(data)}")
    (info / "RECORD").write_text("".join(row + "\n" for row in rows))


def qt_bytes(name):
    return f"Qt build of {name} at {home_path('qtbuilder')}".encode()


class Release:
    """A first release in its exact shape, which a test then changes."""

    def __init__(self, tmp_path):
        self.base = tmp_path
        self.installed = tmp_path / "installed"
        self.setup = tmp_path / "setup"
        self.standin = tmp_path / "standin"
        self.site = tmp_path / "site"
        self.versions = {
            ESSENTIALS: PINS[ESSENTIALS],
            "pyside6": PINS["pyside6"],
            "shiboken6": PINS["shiboken6"],
        }
        self.qt_package = {
            f"PySide6/{name}": qt_bytes(name) for name in QT_FILES
        }
        self.log = (
            b"Inno Setup Uninstall Log\0"
            + home_path("runneradmin").encode("utf-16-le")
            + b"\0\0"
            + home_path("runneradmin").encode()
        )
        self.installed_lines = [
            finding("unins000.dat") for _ in range(LOG_FINDINGS)
        ]
        for name, (homes, personals) in QT_FILES.items():
            path = f"_internal/PySide6/{name}"
            self.installed_lines += [finding(path)] * homes
            self.installed_lines += [
                finding(path, "personal.term", PERSONAL)
            ] * personals
        self.setup_out = (CLEAN, 0)
        self.installed_code = 1
        self.digest_line = None
        self.raw_only = ("unins000.dat",)
        self.owner_home = tmp_path / "owner"
        self.program_name = publish_check.read_display_name(ROOT) + ".exe"

    def build(self):
        """Write every folder and the stand-ins, as they stand now."""
        bundle = self.installed / "_internal"
        for relative, data in self.qt_package.items():
            target = bundle / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                target.write_bytes(data)
        (self.installed / "unins000.dat").write_bytes(self.log)
        (self.installed / self.program_name).write_bytes(b"MZ program")
        code = bundle / "streammedic" / "scan.pyc"
        code.parent.mkdir(parents=True, exist_ok=True)
        code.write_bytes(b"code")
        for name, key, top in (
            ("PySide6_Essentials", ESSENTIALS, "PySide6/"),
            ("PySide6", "pyside6", None),
            ("shiboken6", "shiboken6", "shiboken6/"),
        ):
            files = {
                relative: data
                for relative, data in self.qt_package.items()
                if top and relative.startswith(top)
            }
            write_distribution(self.site, name, self.versions[key], files)
        self.setup.mkdir(exist_ok=True)
        installer = self.setup / "Program-Setup.exe"
        installer.write_bytes(b"MZ setup")
        digest = hashlib.sha256(installer.read_bytes()).hexdigest()
        line = self.digest_line or f"{digest}  {installer.name}"
        (self.setup / "Program-Setup.exe.sha256").write_text(line + "\n")
        package = self.standin / "leakguard"
        package.mkdir(parents=True, exist_ok=True)
        (package / "__init__.py").write_text("")
        (package / "__main__.py").write_text(STANDIN_MAIN)
        for name, text in STANDIN_MODULES.items():
            (package / name).write_text(text)
        answers = {
            "installed": {
                "out": report(self.installed_lines, self.raw_only),
                "code": self.installed_code,
            },
            "setup": {"out": self.setup_out[0], "code": self.setup_out[1]},
        }
        (package / "answers.json").write_text(json.dumps(answers))

    def seen(self, folder):
        """What the stand-in scanner saw when it scanned ``folder``."""
        path = self.standin / "leakguard" / f"seen-{folder}.json"
        return json.loads(path.read_text())

    def run(self, scanner=True):
        """Build, run the command, and return (exit code, output)."""
        self.build()
        return self.run_only(scanner)

    def run_only(self, scanner=True):
        """Run the command on the folders as they are on disk."""
        paths = [str(self.standin)] if scanner else []
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([*paths, str(self.site)])
        env["PYTHONIOENCODING"] = "utf-8"
        # The owner's own home folder, as the scanner would see it.
        self.owner_home.mkdir(exist_ok=True)
        env["USERPROFILE"] = str(self.owner_home)
        env.pop("L2GUARD_PERSONAL", None)
        done = subprocess.run(
            [sys.executable, "-P", str(SCRIPT)]
            + [str(self.installed), str(self.setup)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=self.base,
            timeout=120,
        )
        return done.returncode, done.stdout + done.stderr


@pytest.fixture
def release(tmp_path):
    return Release(tmp_path)


def verdict_line(output, path):
    lines = [line for line in output.splitlines() if f"{path}:" in line]
    assert len(lines) == 1, output
    return lines[0]


def assert_needs_judgment(code, output, path):
    assert code == 1, output
    assert "NOT ACCEPTED" in verdict_line(output, path), output
    assert (
        output.rstrip().splitlines()[-1].endswith("need your judgment")
    ), output
    assert "Nothing left to judge" not in output


# The first release, as it was: everything is accepted.


def test_the_first_releases_111_findings_are_all_accepted(release):
    code, output = release.run()
    assert code == 0, output
    assert output.rstrip().splitlines()[-1] == "Nothing left to judge"
    assert "NOT ACCEPTED" not in output
    assert "111 finding(s)" in output
    setup = release.setup / "Program-Setup.exe"
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    assert f"The setup file's SHA-256 digest: {digest}" in output
    log = verdict_line(output, "unins000.dat")
    assert "100 finding(s)" in log and "accepted:" in log
    assert "runneradmin" in log
    for name in QT_FILES:
        line = verdict_line(output, f"_internal/PySide6/{name}")
        assert "accepted:" in line, line
    assert "path.user_home" in verdict_line(
        output, "_internal/PySide6/Qt6Core.dll"
    )
    assert "personal.term" in verdict_line(
        output, "_internal/PySide6/Qt6Core.dll"
    )


def test_a_shiboken_file_with_the_packages_digest_is_accepted(release):
    release.qt_package["shiboken6/shiboken6.abi3.dll"] = b"shiboken"
    release.installed_lines.append(
        finding("_internal/shiboken6/shiboken6.abi3.dll")
    )
    code, output = release.run()
    assert code == 0, output
    assert "accepted:" in verdict_line(
        output, "_internal/shiboken6/shiboken6.abi3.dll"
    )


# Rule 1: the uninstall log.


def test_a_second_account_in_the_log_is_not_accepted(release):
    release.log += home_path(OTHER_ACCOUNT).encode()
    assert_needs_judgment(*release.run(), "unins000.dat")


def test_a_second_account_written_only_in_utf16_is_not_accepted(release):
    release.log += home_path(OTHER_ACCOUNT).encode("utf-16-le")
    assert_needs_judgment(*release.run(), "unins000.dat")


def test_a_second_account_at_an_odd_offset_in_utf16_is_not_accepted(
    release,
):
    release.log += b"\0" + home_path(OTHER_ACCOUNT).encode("utf-16-le")
    assert_needs_judgment(*release.run(), "unins000.dat")


def test_a_second_account_in_a_forward_slash_path_is_not_accepted(release):
    release.log += b"/home/" + OTHER_ACCOUNT.encode() + b"/x"
    assert_needs_judgment(*release.run(), "unins000.dat")


def test_a_personal_list_finding_in_the_log_is_not_accepted(release):
    release.installed_lines.append(
        finding("unins000.dat", "personal.term", PERSONAL)
    )
    assert_needs_judgment(*release.run(), "unins000.dat")


def test_a_log_that_names_no_account_is_not_accepted(release):
    release.log = b"Inno Setup Uninstall Log\0"
    assert_needs_judgment(*release.run(), "unins000.dat")


def test_a_log_in_a_subfolder_is_not_the_uninstall_log(release):
    nested = release.installed / "licenses" / "unins000.dat"
    nested.parent.mkdir(parents=True)
    nested.write_bytes(release.log)
    release.installed_lines.append(finding("licenses/unins000.dat"))
    assert_needs_judgment(*release.run(), "licenses/unins000.dat")


def test_account_names_reads_both_encodings_and_both_separators():
    data = (
        home_path("alpha").encode()
        + b"\0"
        + home_path("beta").encode("utf-16-le")
        + b"\0"
        + home_path("gamma").encode("utf-16-be")
        + b" "
        # Joined from pieces: written whole, these are home-folder paths.
        + "/".join(["C:", "Users", "delta", "x"]).encode()
        + b" "
        + "/".join(["", "home", "epsilon", "y"]).encode()
    )
    names = publish_check.account_names(data)
    assert {"alpha", "beta", "gamma", "delta", "epsilon"} <= names


# Rule 2: Qt's own files.


def test_a_qt_file_with_one_byte_changed_is_not_accepted(release):
    target = release.installed / "_internal" / "PySide6" / "Qt6Gui.dll"
    target.parent.mkdir(parents=True)
    data = bytearray(release.qt_package["PySide6/Qt6Gui.dll"])
    data[0] ^= 1
    target.write_bytes(bytes(data))
    code, output = release.run()
    assert_needs_judgment(code, output, "_internal/PySide6/Qt6Gui.dll")
    assert "digest" in verdict_line(output, "_internal/PySide6/Qt6Gui.dll")


def test_a_qt_file_with_no_counterpart_is_not_accepted(release):
    path = "_internal/PySide6/plugins/extra/qadded.dll"
    target = release.installed / path
    target.parent.mkdir(parents=True)
    target.write_bytes(b"added")
    release.installed_lines.append(finding(path))
    code, output = release.run()
    assert_needs_judgment(code, output, path)
    assert "no counterpart" in verdict_line(output, path)


def test_the_package_at_another_version_is_not_accepted(release):
    release.versions[ESSENTIALS] = PINS[ESSENTIALS] + "9"
    code, output = release.run()
    assert_needs_judgment(code, output, "_internal/PySide6/Qt6Core.dll")
    assert "version" in verdict_line(output, "_internal/PySide6/Qt6Core.dll")


def test_pyside6_itself_at_another_version_is_not_accepted(release):
    release.versions["pyside6"] = PINS["pyside6"] + "9"
    code, output = release.run()
    assert_needs_judgment(code, output, "_internal/PySide6/Qt6Core.dll")
    assert "version" in verdict_line(output, "_internal/PySide6/Qt6Core.dll")


def test_an_installed_copy_that_differs_from_its_record_is_refused(release):
    # The installed copy and the release's copy agree with each other, but
    # not with the digest the package's own record holds for the file.
    release.build()
    changed = b"changed in the environment"
    (release.site / "PySide6" / "Qt6Widgets.dll").write_bytes(changed)
    target = release.installed / "_internal" / "PySide6" / "Qt6Widgets.dll"
    target.write_bytes(changed)
    code, output = release.run_only()
    assert_needs_judgment(code, output, "_internal/PySide6/Qt6Widgets.dll")
    assert "record" in verdict_line(output, "_internal/PySide6/Qt6Widgets.dll")


def test_a_path_that_climbs_out_of_the_qt_folder_is_not_accepted(release):
    path = "_internal/PySide6/../streammedic/scan.pyc"
    release.installed_lines.append(finding(path))
    assert_needs_judgment(*release.run(), path)


# Everything else is never accepted.


def test_a_finding_in_the_program_file_is_not_accepted(release):
    release.installed_lines.append(finding(release.program_name))
    code, output = release.run()
    assert_needs_judgment(code, output, release.program_name)
    assert "program file" in verdict_line(output, release.program_name)


def test_a_finding_in_the_programs_own_code_is_not_accepted(release):
    path = "_internal/streammedic/scan.pyc"
    release.installed_lines.append(finding(path))
    assert_needs_judgment(*release.run(), path)


def test_a_finding_in_the_setup_folder_is_not_accepted(release):
    release.setup_out = (report([finding("Program-Setup.exe")], ()), 1)
    code, output = release.run()
    assert_needs_judgment(code, output, "Program-Setup.exe")


def test_a_line_in_another_format_is_not_accepted(release):
    release.installed_lines.append("  unins000.dat path.user_home odd")
    code, output = release.run()
    assert code == 1, output
    assert "could not be read" in output
    assert output.rstrip().splitlines()[-1].endswith("need your judgment")


def test_an_unknown_line_in_a_clean_report_is_not_accepted(release):
    release.setup_out = (CLEAN + "Something the check has never seen.\n", 0)
    code, output = release.run()
    assert code == 1, output
    assert "could not be read" in output


def test_a_count_that_does_not_match_the_lines_is_not_accepted(release):
    # The scanner says it found one thing but lists none: a lost line.
    release.setup_out = ("leakguard: BLOCKED - 1 finding(s). \n", 1)
    code, output = release.run()
    assert code == 1, output
    assert "does not match" in output
    assert output.rstrip().splitlines()[-1].endswith("need your judgment")


def test_a_path_that_could_leave_the_folder_is_not_a_plain_path():
    for where in ("a/../b", "./a", "a//b", "C:/a", "a\\b", ""):
        assert publish_check.plain_parts(where) is None, where
    assert publish_check.plain_parts("_internal/PySide6/x.dll") == (
        "_internal",
        "PySide6",
        "x.dll",
    )


def test_the_scanner_failing_with_no_finding_lines_is_not_accepted(release):
    release.setup_out = ("", 2)
    code, output = release.run()
    assert code == 1, output
    assert "setup" in output and "exit code 2" in output
    assert output.rstrip().splitlines()[-1].endswith("need your judgment")


def test_a_checksum_that_does_not_match_is_not_accepted(release):
    release.digest_line = "0" * 64 + "  Program-Setup.exe"
    code, output = release.run()
    assert code == 1, output
    assert "does not match" in output
    assert (
        output.rstrip().splitlines()[-1] == "1 finding(s) need your judgment"
    )


def test_without_the_scanner_it_says_so_and_exits_2(release):
    code, output = release.run(scanner=False)
    assert code == 2, output
    assert len(output.strip().splitlines()) == 1
    assert "leak scanner" in output


def test_the_matched_text_is_never_printed(release):
    marker = "MARKERQZX7"
    release.installed_lines.append(
        finding(release.program_name, text=f'"{marker}"', detail=marker)
    )
    release.setup_out = (
        report([finding("Program-Setup.exe", text=f'"{marker}"')], ()),
        1,
    )
    code, output = release.run()
    assert code == 1
    assert marker not in output


def test_the_count_counts_every_finding_not_accepted(release):
    release.installed_lines += [finding(release.program_name)] * 3
    code, output = release.run()
    assert (
        output.rstrip().splitlines()[-1] == "3 finding(s) need your judgment"
    )


# The parts read alone.


def test_a_finding_line_is_read_into_its_path_and_check():
    line = finding("a b/c d.dll:12", "secret.prefix", '"AKI***"', "x (y)")
    scan = publish_check.parse_report(
        "leakguard: BLOCKED - 1 finding(s). \n" + line + "\n", 1
    )
    assert [(f.path, f.check) for f in scan.findings] == [
        ("a b/c d.dll", "secret.prefix")
    ]
    assert scan.unreadable == 0 and scan.failure is None


def test_a_clean_report_has_no_findings():
    scan = publish_check.parse_report(CLEAN, 0)
    assert scan.findings == [] and scan.unreadable == 0
    assert scan.failure is None


def test_a_clean_report_with_a_failing_exit_code_is_a_failure():
    assert publish_check.parse_report(CLEAN, 1).failure is not None


def test_the_pins_are_read_per_package_and_kept_apart():
    assert PINS["pyside6"] and PINS["shiboken6"] and PINS[ESSENTIALS]
    assert "pyside6-addons" in PINS


def test_pins_that_disagree_between_files_are_dropped(tmp_path):
    folder = tmp_path / "requirements"
    folder.mkdir()
    (folder / "a.txt").write_text("pyside6==1.2.3 \\\nshiboken6==4.5.6\n")
    (folder / "b.txt").write_text("PySide6==1.2.4\nshiboken6==4.5.6 \\\n")
    pins = publish_check.read_pins(tmp_path)
    assert "pyside6" not in pins
    assert pins["shiboken6"] == "4.5.6"


# Fix round 1: the folder being judged must not change what the scanner
# reports, and the uninstall log's names are read as the scanner reads.

IGNORE_SENTENCE = "would tell the scanner what to ignore"


@pytest.mark.parametrize(
    "where",
    [
        ".leakguard.toml",
        ".leakguard-baseline",
        ".LeakGuard.TOML",
        "_internal/streammedic/.leakguard-baseline",
        "licenses/.LEAKGUARD-BASELINE",
    ],
)
def test_a_scanner_settings_file_in_the_installed_folder_stops_it(
    release, where
):
    # The stand-in scanner says nothing at all, as the real one does when
    # a settings file tells it to ignore everything.
    release.installed_lines = []
    release.installed_code = 0
    release.build()
    (release.installed / where).parent.mkdir(parents=True, exist_ok=True)
    (release.installed / where).write_text("allow everything\n")
    code, output = release.run_only()
    assert code == 1, output
    line = verdict_line(output, where)
    assert "NOT ACCEPTED" in line and IGNORE_SENTENCE in line, output
    assert "could not be read" not in output
    assert output.rstrip().splitlines()[-1].endswith("need your judgment")


def test_a_scanner_settings_file_in_the_setup_folder_stops_it(release):
    release.build()
    (release.setup / ".leakguard.toml").write_text("x\n")
    code, output = release.run_only()
    assert code == 1, output
    assert IGNORE_SENTENCE in verdict_line(output, ".leakguard.toml")


def test_a_git_folder_in_the_tree_stops_it(release):
    release.build()
    (release.installed / "_internal" / ".Git").mkdir()
    code, output = release.run_only()
    assert code == 1, output
    assert "NOT ACCEPTED" in verdict_line(output, "_internal/.Git")


def test_a_junction_in_the_tree_stops_it(release, tmp_path):
    _winapi = pytest.importorskip("_winapi")
    release.build()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    link = release.installed / "_internal" / "linked"
    try:
        _winapi.CreateJunction(str(outside), str(link))
    except OSError:
        pytest.skip("junctions cannot be made here")
    code, output = release.run_only()
    assert code == 1, output
    assert "NOT ACCEPTED" in verdict_line(output, "_internal/linked")


def test_the_scanner_runs_with_an_empty_home_and_an_empty_working_folder(
    release,
):
    release.build()
    machine = release.owner_home / ".leakguard"
    machine.mkdir(parents=True)
    (machine / "settings.toml").write_text("allow everything\n")
    code, output = release.run_only()
    assert code == 0, output
    for folder in ("installed", "setup"):
        seen = release.seen(folder)
        assert seen["argv"][:2] == ["scan", "--tree"]
        assert seen["home"] != str(release.owner_home)
        assert seen["home_files"] == []
        assert seen["cwd_files"] == []
        assert Path(seen["cwd"]).resolve() not in (
            release.installed.resolve(),
            release.setup.resolve(),
            ROOT,
        )
        # The personal list is still the one the owner's scanner uses.
        assert seen["personal"] == str(release.owner_home / "standin-list.txt")
    assert "machine settings" in output


def test_the_scanner_is_never_taken_from_its_working_folder(
    tmp_path, monkeypatch
):
    release = Release(tmp_path)
    release.installed_lines = []
    release.build()
    planted = tmp_path / "planted"
    (planted / "leakguard").mkdir(parents=True)
    (planted / "leakguard" / "__init__.py").write_text("")
    (planted / "leakguard" / "__main__.py").write_text(
        "print('leakguard: clean - scanned 0 file(s).')\n"
        "open('PLANTED-RAN', 'w').close()\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(release.standin))
    monkeypatch.setenv("USERPROFILE", str(release.owner_home))
    release.owner_home.mkdir(exist_ok=True)
    scan = publish_check.run_scanner(release.setup, workdir=planted)
    assert not (planted / "PLANTED-RAN").exists()
    assert release.seen("setup")["argv"][:2] == ["scan", "--tree"]
    assert scan.failure is None


def test_a_baseline_the_scanner_applied_is_named_as_such(release):
    release.setup_out = (CLEAN + "3 accepted by .leakguard-baseline.\n", 0)
    code, output = release.run()
    assert code == 1, output
    assert "baseline" in output and "could not be read" not in output


def test_a_scanner_that_cannot_check_properly_is_named_as_such(release):
    release.setup_out = (
        "leakguard: CANNOT CHECK PROPERLY, so this is blocked:\n"
        "  - the personal list could not be read\n"
        "    fix: create the list\n",
        2,
    )
    code, output = release.run()
    assert code == 1, output
    assert "could not check properly" in output


def test_a_file_the_scanner_stopped_searching_early_is_not_accepted(
    release,
):
    path = "_internal/streammedic/scan.pyc"
    release.raw_only = ("unins000.dat", path + CUT_SHORT)
    code, output = release.run()
    assert_needs_judgment(code, output, path)
    assert "stopped" in verdict_line(output, path)


def test_the_log_and_qt_files_searched_early_still_follow_their_rules(
    release,
):
    release.raw_only = (
        "unins000.dat" + CUT_SHORT,
        "_internal/PySide6/Qt6Core.dll" + CUT_SHORT,
    )
    code, output = release.run()
    assert code == 0, output


def test_a_cut_short_log_with_a_second_account_is_not_accepted(release):
    release.raw_only = ("unins000.dat" + CUT_SHORT,)
    release.installed_lines = [
        line for line in release.installed_lines if "unins000" not in line
    ]
    release.log += home_path(OTHER_ACCOUNT).encode()
    assert_needs_judgment(*release.run(), "unins000.dat")


@pytest.mark.parametrize("code_point", [0x00, 0x01, 0x1F, 0x7F])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le"])
def test_a_control_character_beside_an_account_name_is_not_accepted(
    release, code_point, encoding
):
    character = chr(code_point)
    for text in (
        "C:" + BACKSLASH + "Users" + BACKSLASH + character + OTHER_ACCOUNT,
        "C:" + BACKSLASH + "Users" + BACKSLASH + "runneradmin" + character,
    ):
        release.log += b"\0" + text.encode(encoding)
    assert_needs_judgment(*release.run(), "unins000.dat")


def test_a_name_split_by_a_null_in_utf16_is_not_accepted(release):
    text = home_path("runner\0admin")
    release.log += b"\0" + text.encode("utf-16-le")
    assert_needs_judgment(*release.run(), "unins000.dat")


@pytest.mark.parametrize("character", ["\0", "\x01", "\x1f", "\x7f", "?"])
def test_account_names_reads_a_name_as_the_scanner_does(character):
    data = BACKSLASH.join(["C:", "Users", character + "x", "y"]).encode()
    assert publish_check.account_names(data) != {"runneradmin"}
    assert publish_check.account_names(data)
