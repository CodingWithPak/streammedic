"""The check before publishing a release, as one command.

    python publish_check.py <installed folder> <setup folder>

``<installed folder>`` is the unpacked ``program-folder-attempt-<N>``
artifact: what the installer put on GitHub's machine. ``<setup folder>``
holds only the setup file and its ``.sha256`` file, as downloaded from the
draft release. The leak scanner (the owner's own tool, ``leakguard``) must
be importable, for example with its folder on ``PYTHONPATH``.

The command runs the scanner on both folders, judges every finding by the
two rules below, compares the setup file with its ``.sha256`` file, and
ends with "Nothing left to judge" (exit code 0) or "N finding(s) need your
judgment" (exit code 1). Without the scanner it says so and exits 2.

A finding is accepted only in these two cases, each proven on the bytes at
hand on every run:

1. The uninstall log, ``unins000.dat`` at the top of the installed folder:
   every finding there is a home-folder path, and the only account name
   that follows ``Users\\`` (or ``home/``) anywhere in the file, read as
   single-byte text and as UTF-16 in both byte orders, is GitHub's build
   account.
2. Qt's own files, under ``_internal\\PySide6`` or ``_internal\\shiboken6``:
   the file has the same SHA-256 as the same file of the package installed
   in this environment, that copy still matches the package's own record,
   and the package (and PySide6 or shiboken6 itself) is at the version
   pinned in ``requirements/``.

Everything else is not accepted: any other file, anything in the setup
folder, a line of the scanner's report that is not in its known form, a
report that does not add up, and a file the scanner stopped searching
early unless one of the two rules, which read the whole file, accepts it.
The command prints file names, check names and its verdicts; it never
prints the text a finding matched.

The folders being judged must not be able to change what the scanner
reports. Before it scans a folder, the command walks it and refuses (each
file NOT ACCEPTED, and that folder not scanned) when it holds anything
the scanner would read as settings or a baseline (any name starting with
``.leakguard``, in any letter case, anywhere), a ``.git`` folder (the
scanner does not look inside one), or a link or junction (the scanner may
not follow it). The scanner then runs with ``-P``, from an empty working
folder of its own, with ``USERPROFILE`` pointing at an empty home folder
of its own, so neither the folders, the working folder nor the owner's
machine settings can add allowances. Its personal list is passed by path,
worked out by the scanner's own code, so the list itself is never opened
here.

Standard library only. The program's name comes from
``src/streammedic/release_facts.py``, never typed here.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import os
import re
import runpy
import subprocess
import sys
import tempfile
from base64 import urlsafe_b64decode
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# ``python -P`` leaves the script's own folder off the import path, so the
# helpers next to this file are put on it by name.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from buildtools.facts import FACTS_FILE  # noqa: E402

SCANNER = "leakguard"
NO_SCANNER = (
    "The leak scanner cannot be run: Python cannot find the 'leakguard'"
    " module, so put the scanner's folder on PYTHONPATH and run this again."
)
NO_SCANNER_PARTS = (
    "The leak scanner cannot be run safely: its 'personal_list' or"
    " 'settings' module is not the one this check was written for."
)

# What a scanned folder could hold to change what the scanner reports.
# The scanner reads ``.leakguard.toml`` and ``.leakguard-baseline`` from
# the top of the folder (leakguard/sources.py, ``tree_input``); every name
# with this prefix is refused, at any depth and in any letter case.
SCANNER_FILES = ".leakguard"
GIT_FOLDER = ".git"
IGNORE_REASON = (
    "this file would tell the scanner what to ignore; remove it and run"
    " the check again"
)
GIT_REASON = "the scanner does not look inside a .git folder"
LINK_REASON = "a link or junction, which the scanner may not follow"
# Generous: the installed folder is tens of megabytes of raw bytes.
SCAN_LIMIT = 3600
CHUNK = 2**20

UNINSTALL_LOG = "unins000.dat"
# GitHub's own build account: the home folder the installer ran under.
BUILD_ACCOUNT = "runneradmin"
HOME_CHECK = "path.user_home"
BUNDLE = "_internal"
PACKAGE = FACTS_FILE.parent.name
# Each Qt folder, the package named after it, and how to tell which
# pinned packages may hold its files.
QT_FOLDERS = {"PySide6": "pyside6", "shiboken6": "shiboken6"}

# The scanner's report, line by line. A line that fits none of these is
# not understood, and so never accepted.
FINDING = re.compile(
    r"  (?P<where>\S.*?)  (?P<check>[a-z]+(?:\.[a-z_]+)+)"
    r'  "(?P<text>.*)"  \((?P<detail>.*)\)  \[id [0-9a-f]+\]'
)
LINE_NUMBER = re.compile(r":[0-9]+$")
BLOCKED = re.compile(r"leakguard: BLOCKED - ([0-9]+) finding\(s\)\. ?")
CLEAN = re.compile(r"leakguard: clean - scanned [0-9]+ file\(s\)\.")
FIX = re.compile(r"      fix: .*")
BASELINE_HINT = (
    "To accept a false alarm, add its id and a written reason as one line"
    " in .leakguard-baseline."
)
RAW_ONLY = re.compile(
    r"Not inspected, or search cut short \(([0-9]+) file\(s\); raw bytes"
    r" were searched for personal terms and home paths\):"
)
RAW_ONLY_FILE = re.compile(r"  (\S.*)")
# A file whose raw search the scanner stopped early (leakguard/checks/
# raw.py, ``MAX_MARKER_HITS``): a file can hide a path behind many others.
CUT_SHORT_FILE = re.compile(
    r"  (\S.*) \(home-path search stopped after [0-9]+ matches\)"
)
BASELINE_USED = re.compile(r"[0-9]+ accepted by \.leakguard-baseline\.")
CANNOT_CHECK = "leakguard: CANNOT CHECK PROPERLY, so this is blocked:"
CANNOT_CHECK_DETAIL = re.compile(r"  - .*|    fix: .*")

# An account name after a home-folder root. The name is read with the
# scanner's own character class for ``path.user_home`` (leakguard/checks/
# paths.py, ``_NAME``), but may be empty, so that anything after the root
# other than a plain name (a control character, a character Windows does
# not allow in a name) is a name that is not the build account.
ACCOUNT = re.compile(
    r"(?i)(?<![A-Za-z0-9_])(?:users|home)[\\/]+([^\\/\s\"'<>:*?|`]*)"
)
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)", re.MULTILINE)


@dataclass(frozen=True)
class Finding:
    """One finding: the file it is in (as the scanner wrote it) and the
    check that made it. The matched text is not kept."""

    path: str
    check: str


@dataclass
class ScanReport:
    """What one scanner run said, read strictly."""

    findings: list[Finding] = field(default_factory=list)
    unreadable: int = 0
    raw_only: int = 0
    cut_short: list[str] = field(default_factory=list)
    failure: str | None = None


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    reason: str


def canonical(name: str) -> str:
    """A package name in the one form pip compares (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def read_display_name(root: Path = ROOT) -> str:
    return runpy.run_path(str(root / FACTS_FILE))["DISPLAY_NAME"]


def read_pins(root: Path = ROOT) -> dict[str, str]:
    """Every ``name==version`` in ``requirements/*.txt``, by canonical name.

    A package pinned to different versions in two files has no pin.
    """
    pins: dict[str, str] = {}
    disagreeing: set[str] = set()
    for path in sorted((root / "requirements").glob("*.txt")):
        for name, version in PIN.findall(path.read_text(encoding="utf-8")):
            key = canonical(name)
            if pins.setdefault(key, version) != version:
                disagreeing.add(key)
    return {key: pin for key, pin in pins.items() if key not in disagreeing}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


# Reading the scanner's report.


def parse_report(text: str, exit_code: int) -> ScanReport:
    """Read the scanner's report. Anything unexpected is counted, never
    skipped: unknown lines in ``unreadable``, a report that does not add up
    or a wrong exit code in ``failure``."""
    scan = ScanReport()
    tally = Tally()
    for line in text.splitlines():
        # A finding line is read as a finding wherever it stands, so the
        # list of raw-byte files can never swallow one.
        if found := FINDING.fullmatch(line):
            where = LINE_NUMBER.sub("", found["where"])
            scan.findings.append(Finding(where, found["check"]))
        elif tally.raw_declared is not None and (
            found := CUT_SHORT_FILE.fullmatch(line)
        ):
            scan.raw_only += 1
            scan.cut_short.append(found[1])
        elif tally.raw_declared is not None and RAW_ONLY_FILE.fullmatch(line):
            scan.raw_only += 1
        elif found := BLOCKED.fullmatch(line):
            tally.declared = int(found[1]) if tally.declared is None else -1
        elif CLEAN.fullmatch(line):
            tally.clean += 1
        elif FIX.fullmatch(line) or line == BASELINE_HINT:
            continue
        elif found := RAW_ONLY.fullmatch(line):
            tally.raw_declared = int(found[1])
        elif BASELINE_USED.fullmatch(line):
            tally.baseline_used = True
        elif line == CANNOT_CHECK:
            tally.cannot_check = True
        elif tally.cannot_check and CANNOT_CHECK_DETAIL.fullmatch(line):
            continue
        else:
            scan.unreadable += 1
    scan.failure = report_failure(scan, exit_code, tally)
    return scan


@dataclass
class Tally:
    """The summary lines of one report, as counted while reading it."""

    declared: int | None = None
    clean: int = 0
    raw_declared: int | None = None
    baseline_used: bool = False
    cannot_check: bool = False


def report_failure(scan: ScanReport, exit_code: int, tally: Tally):
    """A sentence when the report does not add up, else None."""
    declared, clean = tally.declared, tally.clean
    if tally.cannot_check:
        return "the scanner could not check properly; run it alone to see why"
    if tally.baseline_used:
        return "the scanner left out findings listed in a baseline file"
    if exit_code not in (0, 1):
        return f"the scanner ended with exit code {exit_code}"
    if exit_code == 0 and (clean != 1 or declared is not None):
        return "the scanner ended with exit code 0 without its clean line"
    if exit_code == 0 and scan.findings:
        return "the scanner ended with exit code 0 but listed findings"
    if exit_code == 1 and (declared is None or clean):
        return "the scanner ended with exit code 1 without its findings line"
    if exit_code == 1 and declared != len(scan.findings):
        return (
            "the number of findings the scanner gave does not match its lines"
        )
    if tally.raw_declared is not None and tally.raw_declared != scan.raw_only:
        return (
            "the scanner's list of files searched as raw bytes is incomplete"
        )
    return None


def scanner_available() -> bool:
    return importlib.util.find_spec(SCANNER) is not None


def scanner_parts():
    """The scanner's own ``personal_list`` and ``settings`` modules, or
    None when they are missing or not the shape this check expects."""
    try:
        personal = importlib.import_module(f"{SCANNER}.personal_list")
        settings = importlib.import_module(f"{SCANNER}.settings")
        personal.ENV_VAR, personal.list_path
        settings.MACHINE_FILE, settings.leakguard_home
    except (ImportError, AttributeError):
        return None
    return personal, settings


def machine_settings_exist(settings) -> bool:
    """True when the owner's scanner has a machine settings file."""
    return (Path(settings.leakguard_home()) / settings.MACHINE_FILE).is_file()


def scanner_environment(personal, home: Path) -> dict[str, str]:
    """The environment the scanner runs in.

    ``USERPROFILE`` (and ``HOME``) point at ``home``, an empty folder, so
    the scanner finds no machine settings file there. The personal list's
    path is worked out first, by the scanner's own code in the owner's
    environment, and passed in the variable the scanner reads, so the list
    stays in effect. The list itself is never opened here.
    """
    environment = dict(os.environ, PYTHONIOENCODING="utf-8")
    environment[personal.ENV_VAR] = str(personal.list_path())
    environment["USERPROFILE"] = str(home)
    environment["HOME"] = str(home)
    return environment


def run_scanner(folder: Path, workdir: Path, environment=None) -> ScanReport:
    """Run the scanner on ``folder`` from ``workdir`` and read its report.

    ``-P`` keeps the working folder off the scanner's import path, so a
    module there can never stand in for the scanner; ``workdir`` should be
    an empty folder of the check's own.
    """
    if environment is None:
        environment = dict(os.environ, PYTHONIOENCODING="utf-8")
    command = [sys.executable, "-P", "-m", SCANNER, "scan", "--tree"]
    try:
        done = subprocess.run(
            command + [str(folder)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            cwd=workdir,
            timeout=SCAN_LIMIT,
        )
    except subprocess.TimeoutExpired:
        return ScanReport(
            failure=f"the scanner did not finish within {SCAN_LIMIT} seconds"
        )
    return parse_report(done.stdout, done.returncode)


def scanner_inputs(folder: Path) -> list[tuple[str, str]]:
    """Everything in ``folder`` that could change what the scanner reports,
    as (path inside the folder, reason), found before it is scanned."""
    found = []
    pending = [folder]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in sorted(entries, key=lambda item: item.name):
                where = Path(entry.path).relative_to(folder).as_posix()
                name = entry.name.casefold()
                if entry.is_symlink() or os.path.isjunction(entry.path):
                    found.append((where, LINK_REASON))
                elif name.startswith(SCANNER_FILES):
                    found.append((where, IGNORE_REASON))
                elif name == GIT_FOLDER:
                    found.append((where, GIT_REASON))
                elif entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
    return sorted(found)


# The rules.


def account_names(data: bytes) -> set[str]:
    """Every account name after a home-folder root in ``data``, read as
    single-byte text and as UTF-16 in both byte orders and alignments."""
    texts = [data.decode("latin-1")]
    for codec in ("utf-16-le", "utf-16-be"):
        for start in (0, 1):
            piece = data[start:]
            piece = piece[: len(piece) // 2 * 2]
            texts.append(piece.decode(codec, "replace"))
    return {name for text in texts for name in ACCOUNT.findall(text)}


def judge_uninstall_log(path: Path, checks: set[str]) -> Verdict:
    """Rule 1: home-folder paths of the build account only."""
    if checks != {HOME_CHECK}:
        return Verdict(False, "a finding that is not a home-folder path")
    names = account_names(path.read_bytes())
    if not names:
        return Verdict(False, "no account name could be read in the file")
    others = names - {BUILD_ACCOUNT}
    if others:
        return Verdict(
            False,
            f"after a home-folder root it has {len(others)} name(s) other"
            f" than {BUILD_ACCOUNT}, or something that is not a plain name",
        )
    return Verdict(
        True,
        "the uninstall log; every finding is a home-folder path and the only"
        f" account it names is {BUILD_ACCOUNT}",
    )


def installed(name: str):
    """The installed distribution called ``name``, or None."""
    try:
        return importlib.metadata.distribution(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def record_digest(entry) -> str | None:
    """The hex SHA-256 a package's record holds for one file, if any."""
    if entry.hash is None or entry.hash.mode != "sha256":
        return None
    padded = entry.hash.value + "=" * (-len(entry.hash.value) % 4)
    try:
        return urlsafe_b64decode(padded).hex()
    except ValueError:
        return None


def owners_of(folder: str, relative: str, pins: dict[str, str]) -> list:
    """The installed, pinned packages whose record lists ``relative``
    (a path such as ``PySide6/Qt6Core.dll``), with the record entry."""
    family = QT_FOLDERS[folder]
    found = []
    for name in sorted(pins):
        if not name.startswith(family):
            continue
        distribution = installed(name)
        for entry in (distribution.files or []) if distribution else []:
            if entry.as_posix() == relative:
                found.append((distribution, entry))
    return found


def version_problem(name: str, pins: dict[str, str]) -> str | None:
    """A sentence when package ``name`` is missing or not at its pin."""
    distribution = installed(name)
    if name not in pins:
        return f"{name} has no single pinned version in requirements/"
    if distribution is None:
        return f"{name} is not installed in this environment"
    if distribution.version != pins[name]:
        return (
            f"the installed {name} is version {distribution.version},"
            f" not the pinned {pins[name]}"
        )
    return None


def judge_qt_file(path: Path, parts: tuple[str, ...]) -> Verdict:
    """Rule 2: byte for byte the pinned package's own file."""
    pins = read_pins()
    folder = parts[1]
    problem = version_problem(QT_FOLDERS[folder], pins)
    if problem:
        return Verdict(False, problem)
    owners = owners_of(folder, "/".join(parts[1:]), pins)
    if not owners:
        return Verdict(False, "no counterpart in the installed package")
    if len(owners) > 1:
        return Verdict(False, "more than one installed package holds it")
    distribution, entry = owners[0]
    name = canonical(distribution.metadata["Name"])
    problem = version_problem(name, pins)
    if problem:
        return Verdict(False, problem)
    counterpart = Path(distribution.locate_file(entry))
    if not counterpart.is_file():
        return Verdict(False, "no counterpart in the installed package")
    expected = sha256_of(counterpart)
    if record_digest(entry) != expected:
        return Verdict(
            False, "the installed copy does not match its package's record"
        )
    if sha256_of(path) != expected:
        return Verdict(
            False, f"its SHA-256 digest differs from the copy in {name}"
        )
    return Verdict(
        True,
        f"Qt's own file, the same SHA-256 as in {name} {pins[name]},"
        " the pinned version",
    )


def plain_parts(where: str) -> tuple[str, ...] | None:
    """The scanner's path as folder parts, or None when it could climb
    out of the folder or is not a plain relative path."""
    parts = tuple(where.split("/"))
    if any(part in ("", ".", "..") or "\\" in part for part in parts):
        return None
    if ":" in where:
        return None
    return parts


def judge_installed_file(
    folder: Path, where: str, checks: set[str], program: str
) -> Verdict:
    """Apply the two rules to one file of the installed folder."""
    parts = plain_parts(where)
    if parts is None:
        return Verdict(False, "the path is not a plain path in the folder")
    path = folder.joinpath(*parts)
    if path.is_symlink() or not path.is_file():
        return Verdict(False, "no such file in the folder")
    if parts == (UNINSTALL_LOG,):
        return judge_uninstall_log(path, checks)
    if len(parts) > 2 and parts[0] == BUNDLE and parts[1] in QT_FOLDERS:
        return judge_qt_file(path, parts)
    if parts == (program,):
        return Verdict(False, "the program file itself is never accepted")
    if parts[:2] == (BUNDLE, PACKAGE):
        return Verdict(False, "the program's own code is never accepted")
    return Verdict(
        False, "only the uninstall log and Qt's own files can be accepted"
    )


# The report to the owner.


def by_file(findings: list[Finding]) -> dict[str, list[Finding]]:
    grouped: dict[str, list[Finding]] = {}
    for finding in findings:
        grouped.setdefault(finding.path, []).append(finding)
    return grouped


def judge_folder(title: str, scan: ScanReport, judge) -> int:
    """Print the verdicts for one folder; return how many need judgment.

    ``judge`` takes a file's path and its set of check names and returns
    a ``Verdict``.
    """
    files = by_file(scan.findings)
    if scan.findings:
        print(
            f"{title}: {len(scan.findings)} finding(s)"
            f" in {len(files)} file(s)."
        )
    else:
        print(f"{title}: no findings.")
    left = 0
    for where, findings in files.items():
        checks = {finding.check for finding in findings}
        verdict = judge(where, checks)
        label = "accepted" if verdict.accepted else "NOT ACCEPTED"
        print(
            f"  {where}: {len(findings)} finding(s)"
            f" ({', '.join(sorted(checks))}) - {label}: {verdict.reason}"
        )
        if not verdict.accepted:
            left += len(findings)
    for where in scan.cut_short:
        if where in files:
            continue  # judged above, by a rule that reads the whole file
        # No finding, but the search stopped early: only a rule that reads
        # the whole file itself can accept it.
        verdict = judge(where, {HOME_CHECK})
        label = "accepted" if verdict.accepted else "NOT ACCEPTED"
        print(
            f"  {where}: the scanner stopped searching it early"
            f" - {label}: {verdict.reason}"
        )
        if not verdict.accepted:
            left += 1
    if scan.unreadable:
        print(
            f"  {scan.unreadable} line(s) of the scanner's report could not"
            " be read - NOT ACCEPTED: each needs a look at the scanner's own"
            " output"
        )
        left += scan.unreadable
    if scan.failure:
        print(f"  The scan itself - NOT ACCEPTED: {scan.failure}")
        left += 1
    if scan.raw_only:
        print(f"  The scanner searched {scan.raw_only} file(s) as raw bytes.")
    return left


def refuse_folder(title: str, inputs: list[tuple[str, str]]) -> int:
    """Print why a folder is not scanned; return how many need judgment."""
    print(
        f"{title}: not scanned, {len(inputs)} item(s) could change what the"
        " scanner reports."
    )
    for where, reason in inputs:
        print(f"  {where}: NOT ACCEPTED: {reason}")
    return len(inputs)


def check_folder(title, folder, judge, workdir, environment) -> int:
    """Walk ``folder`` first, then scan and judge it if nothing in it could
    change the scanner's result; return how many need judgment."""
    inputs = scanner_inputs(folder)
    if inputs:
        return refuse_folder(title, inputs)
    return judge_folder(
        title, run_scanner(folder, workdir, environment), judge
    )


def check_setup_digest(folder: Path) -> tuple[str | None, str | None]:
    """The setup file's SHA-256 digest, and a sentence when the folder is
    not exactly the setup file and a ``.sha256`` file that agrees with it.

    The digest is None when there is no single setup file to work it out.
    """
    entries = sorted(folder.iterdir())
    sums = [entry for entry in entries if entry.name.endswith(".sha256")]
    others = [entry for entry in entries if entry not in sums]
    if len(entries) != 2 or len(sums) != 1 or not others[0].is_file():
        return None, (
            "the folder must hold only the setup file and its .sha256 file"
        )
    setup, checksum = others[0], sums[0]
    digest = sha256_of(setup)
    if checksum.name != setup.name + ".sha256":
        return digest, "the .sha256 file is not named after the setup file"
    written = checksum.read_text(encoding="ascii", errors="replace").strip()
    if written != f"{digest}  {setup.name}":
        return digest, (
            "the setup file's SHA-256 does not match its .sha256 file"
        )
    return digest, None


def folder_argument(text: str) -> Path:
    path = Path(text).resolve()
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"{text!r} is not a folder")
    return path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan a release before it is published."
    )
    parser.add_argument("installed", type=folder_argument)
    parser.add_argument("setup", type=folder_argument)
    args = parser.parse_args(argv)
    if not scanner_available():
        print(NO_SCANNER)
        return 2
    parts = scanner_parts()
    if parts is None:
        print(NO_SCANNER_PARTS)
        return 2
    with tempfile.TemporaryDirectory(prefix="publish-check-") as scratch:
        return check_release(args.installed, args.setup, parts, Path(scratch))


def check_release(installed_folder, setup_folder, parts, scratch) -> int:
    """Scan and judge both folders, with the scanner's empty home and
    working folder made inside ``scratch``; return the exit code."""
    personal, settings = parts
    home, workdir = scratch / "home", scratch / "work"
    home.mkdir()
    workdir.mkdir()
    if machine_settings_exist(settings):
        print(
            "Your scanner's machine settings file was left out: the scanner"
            " runs with an empty home folder of its own."
        )
    environment = scanner_environment(personal, home)
    program = read_display_name() + ".exe"

    def judge_installed(where, checks):
        return judge_installed_file(installed_folder, where, checks, program)

    def judge_setup(where, checks):
        return Verdict(
            False, "nothing in the setup file's folder is ever accepted"
        )

    left = check_folder(
        "The installed folder",
        installed_folder,
        judge_installed,
        workdir,
        environment,
    )
    left += check_folder(
        "The setup file's folder",
        setup_folder,
        judge_setup,
        workdir,
        environment,
    )
    digest, problem = check_setup_digest(setup_folder)
    if digest:
        print(f"The setup file's SHA-256 digest: {digest}")
    if problem:
        print(f"The setup file's digest - NOT ACCEPTED: {problem}.")
        left += 1
    else:
        print("The setup file's SHA-256 matches its .sha256 file.")
    if left:
        print(f"{left} finding(s) need your judgment")
        return 1
    print("Nothing left to judge")
    return 0


if __name__ == "__main__":
    sys.exit(main())
