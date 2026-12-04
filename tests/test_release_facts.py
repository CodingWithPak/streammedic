"""Each release fact, and the version, is written in one place only."""

import ast
import re
import tomllib
import uuid

from streammedic import release_facts
from test_start_route import ROOT

FACTS_FILE = ROOT / "src" / "streammedic" / "release_facts.py"
# Folders that hold no source: tools' output and caches.
SKIPPED = {".git", ".venv", "dist", "build", "__pycache__", ".pytest_cache"}
# Python files the guard does not read, each with its reason. Every other
# Python file in the repository is read, found by walking, so a script
# added later is covered without anyone remembering to list it.
NOT_READ = {
    "src/streammedic/release_facts.py": "the one home of the facts",
}
# Whole folders skipped for the same reason, each with its reason.
NOT_READ_FOLDERS = {
    "tests": "tests hold the expected values on purpose",
}


def project_version():
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def repository_files():
    """Every file in the repository except tools' output and caches."""
    for path in sorted(ROOT.rglob("*")):
        parts = path.relative_to(ROOT).parts
        if path.is_file() and not any(
            part in SKIPPED or part.endswith(".egg-info") for part in parts
        ):
            yield path


def text_of(path):
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None  # a picture or an icon


def string_constants(path):
    """Every string literal in a Python file, docstrings left out."""
    tree = ast.parse(path.read_bytes())
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ) and ast.get_docstring(node, clean=False):
            docstrings.add(id(node.body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def python_files():
    """Every Python file in the repository the guard must read."""
    found = []
    for path in repository_files():
        relative = path.relative_to(ROOT)
        if path.suffix != ".py" or relative.as_posix() in NOT_READ:
            continue
        if relative.parts[0] in NOT_READ_FOLDERS:
            continue
        found.append(path)
    return found


def test_the_facts_have_their_expected_shapes():
    assert release_facts.DISPLAY_NAME == "StreamMedic"
    assert re.fullmatch(r"[A-Za-z]+(\.[A-Za-z]+)+", release_facts.TASKBAR_ID)
    guid = release_facts.INSTALLER_ID
    assert guid.startswith("{") and guid.endswith("}")
    assert str(uuid.UUID(guid[1:-1])).upper() == guid[1:-1]
    # Inno Setup separates mutex names with commas; keep to plain marks.
    assert re.fullmatch(r"[A-Za-z0-9.]+", release_facts.MUTEX_NAME)


def test_no_python_file_but_the_facts_spells_a_fact():
    facts = (
        release_facts.DISPLAY_NAME,
        release_facts.TASKBAR_ID,
        release_facts.INSTALLER_ID,
        release_facts.MUTEX_NAME,
    )
    for path in python_files():
        for text in string_constants(path):
            for fact in facts:
                assert fact not in text, (path.name, fact)


def test_the_guard_reads_the_scripts_at_the_top_and_every_folder():
    names = {p.relative_to(ROOT).as_posix() for p in python_files()}
    for expected in (
        "build_installer.py",
        "install_smoke.py",
        "build_program.py",
        "release_tag.py",
        "buildtools/facts.py",
    ):
        assert expected in names, expected
    assert not names & set(NOT_READ)
    assert not any(name.split("/")[0] in NOT_READ_FOLDERS for name in names)
    assert (ROOT / "src" / "streammedic" / "release_facts.py").is_file()


# The program's name as a workflow can type it: with spaces or hyphens.
TYPED_NAME = re.compile(
    r"(?<![A-Za-z_])stream[ -]?medic(?![A-Za-z_])", re.IGNORECASE
)
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))


def test_a_workflow_types_the_display_name_only_exactly_as_the_facts_do():
    seen = 0
    for path in WORKFLOWS:
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), 1
        ):
            if line.lstrip().startswith("#"):
                continue
            for found in TYPED_NAME.findall(line):
                seen += 1
                assert found == release_facts.DISPLAY_NAME, (
                    path.name,
                    number,
                )
    assert seen >= 2  # the release title and the Start menu check


def test_the_release_title_is_the_display_name_and_the_tag():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(
        encoding="utf-8"
    )
    titles = re.findall(r'--title\s+"([^"]*)"', text)
    assert titles == [f"{release_facts.DISPLAY_NAME} $env:TAG"]


def test_the_identifiers_appear_in_no_other_file():
    guid = release_facts.INSTALLER_ID.strip("{}").lower()
    identifiers = (guid, release_facts.MUTEX_NAME.lower())
    for path in repository_files():
        text = text_of(path)
        if path == FACTS_FILE or text is None:
            continue
        for identifier in identifiers:
            assert identifier not in text.lower(), path.name


def version_patterns(version):
    """The ways a version can be typed: dotted with three or four parts,
    and as Windows' tuple of four numbers."""
    dotted = re.escape(version)
    parts = version.split(".")
    numbers = r",\s*".join([*parts, "0"])
    return [
        re.compile(rf"(?<![\d.]){dotted}(?:\.0)?(?![\d])"),
        re.compile(rf"\(\s*{numbers}\s*\)"),
    ]


def test_the_version_is_typed_only_in_pyproject():
    version = project_version()
    patterns = version_patterns(version)
    for path in repository_files():
        text = text_of(path)
        if path.name == "pyproject.toml" or text is None:
            continue
        for pattern in patterns:
            found = pattern.search(text)
            assert found is None, (path.relative_to(ROOT).as_posix(), version)


def test_the_version_check_catches_each_form():
    # An invented version, so this test holds no copy of the real one.
    patterns = version_patterns("7.3.5")
    for text in ('VERSION = "7.3.5"', "7.3.5.0", "VERSION = (7, 3, 5, 0)"):
        assert any(p.search(text) for p in patterns), text
    for text in ("17.3.5", "7.3.51", "pyflakes==27.3.5"):
        assert not any(p.search(text) for p in patterns), text
