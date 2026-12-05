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

STANDIN_MAIN = """
import json, sys
from pathlib import Path
answers = json.loads((Path(__file__).parent / "answers.json").read_text())
folder = Path(sys.argv[sys.argv.index("--tree") + 1]).name
answer = answers.get(folder, {"out": "", "code": 0})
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
        answers = {
            "installed": {
                "out": report(self.installed_lines),
                "code": self.installed_code,
            },
            "setup": {"out": self.setup_out[0], "code": self.setup_out[1]},
        }
        (package / "answers.json").write_text(json.dumps(answers))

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


def test_a_baseline_line_from_the_scanner_is_not_accepted(release):
    release.setup_out = (CLEAN + "3 accepted by .leakguard-baseline.\n", 0)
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
