"""The README and the files under docs/ name only files that exist.

A document fails here when it links to a file or a picture that is not in
the repository, links to a heading that is not in the file it names, or
writes a path (in a code span or a code block) that is not in the
repository. It also fails when it names a file the project deleted. The
checker is tested on small invented documents, so it is known to fail
when it should.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCUMENTS = [ROOT / "README.md", ROOT / "TODO.md"] + sorted(
    (ROOT / "docs").glob("*.md")
)
# Folders that hold no source: tools' output and caches.
SKIPPED = {".git", ".venv", "dist", "build", "__pycache__", ".pytest_cache"}
# Names a document may write that are made by a build, not kept in Git.
GENERATED_NAMES = {"THIRD-PARTY-NOTICES.txt"}
# Files the project deleted when the installer replaced the launcher.
DELETED_NAMES = (
    "PC Health Check.bat",
    "Create Desktop Shortcut",
    "Build Program.bat",
)
EXTENSIONS = r"(?:py|md|toml|iss|yml|yaml|png|txt|ico)"
PATH_TOKEN = re.compile(
    rf"(?<![\w/\\.%-])((?:[\w.-]+[/\\])*[\w.-]+\.{EXTENSIONS})(?![\w.-])"
)
FENCE = re.compile(r"^```.*?^```", re.DOTALL | re.MULTILINE)
CODE_SPAN = re.compile(r"`([^`\n]+)`")
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
IMG_TAG = re.compile(r"<img\s[^>]*?src=\"([^\"]+)\"", re.IGNORECASE)
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$", re.MULTILINE)


def repository_names(root: Path) -> tuple[set[str], set[str]]:
    """The names at the top of ``root``, and every file name below it."""
    top = {p.name for p in root.iterdir() if p.name not in SKIPPED}
    names = {
        p.name
        for p in root.rglob("*")
        if p.is_file()
        and not any(part in SKIPPED for part in p.relative_to(root).parts)
    }
    return top, names


def slug(heading: str) -> str:
    """The anchor GitHub makes from a heading."""
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_of(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    text = FENCE.sub("", text)
    return {slug(found) for found in HEADING.findall(text)}


def link_problems(text: str, folder: Path, root: Path) -> list[str]:
    found = LINK.findall(text) + IMG_TAG.findall(text)
    problems = []
    for target in found:
        if re.match(r"[a-z][a-z0-9+.-]*:", target, re.IGNORECASE):
            continue  # a web address
        name, _, fragment = target.partition("#")
        if not name:
            continue  # an anchor in the same file: own_anchor_problems
        file = folder / name
        if not file.exists():
            problems.append(f"missing file or picture: {target}")
        elif fragment and file.suffix == ".md":
            if fragment not in anchors_of(file):
                problems.append(f"no heading {fragment!r} in {file.name}")
    return problems


def own_anchor_problems(text: str) -> list[str]:
    anchors = {slug(h) for h in HEADING.findall(FENCE.sub("", text))}
    return [
        f"no heading {target[1:]!r} in this file"
        for target in LINK.findall(text)
        if target.startswith("#") and target[1:] not in anchors
    ]


def path_problems(text: str, root: Path) -> list[str]:
    top, names = repository_names(root)
    spans = FENCE.findall(text) + CODE_SPAN.findall(FENCE.sub("", text))
    problems = []
    for span in spans:
        problems += _whole_span_problems(span, root, top)
        for token in PATH_TOKEN.findall(span):
            path = token.replace("\\", "/").removeprefix("./")
            first = path.split("/")[0]
            if first in SKIPPED or path in GENERATED_NAMES:
                continue
            if "/" in path:
                if not (root / path).exists():
                    problems.append(f"missing path: {token}")
            elif path not in names:
                problems.append(f"missing file: {token}")
    return problems


def _whole_span_problems(span: str, root: Path, top: set[str]) -> list[str]:
    """A folder named alone, such as ``src/streammedic/assets``."""
    path = span.strip().replace("\\", "/").removeprefix("./")
    first = path.split("/")[0]
    if " " in path or "/" not in path or first not in top:
        return []
    return [] if (root / path).exists() else [f"missing path: {span}"]


def deleted_problems(text: str) -> list[str]:
    return [f"names a deleted file: {n}" for n in DELETED_NAMES if n in text]


def problems_in(path: Path, root: Path = ROOT) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return (
        link_problems(text, path.parent, root)
        + own_anchor_problems(text)
        + path_problems(text, root)
        + deleted_problems(text)
    )


@pytest.mark.parametrize(
    "document", DOCUMENTS, ids=lambda p: str(p.relative_to(ROOT))
)
def test_the_document_names_only_what_exists(document):
    assert problems_in(document) == []


def test_the_documents_were_found():
    names = {d.name for d in DOCUMENTS}
    assert {"README.md", "TODO.md", "HOW-IT-WORKS.md"} <= names
    assert {"PRIVACY.md", "DEVELOPING.md", "RELEASING.md"} <= names


# The checker itself, on a small invented repository.


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "src" / "pkg" / "real.py").write_text("x = 1\n")
    (tmp_path / "docs" / "images").mkdir(parents=True)
    (tmp_path / "docs" / "images" / "real.png").write_bytes(b"png")
    (tmp_path / "docs" / "other.md").write_text("# Other\n\n## A part\n")
    (tmp_path / "pyproject.toml").write_text("")
    return tmp_path


def check(repo, text, folder="docs"):
    document = repo / folder / "doc.md"
    document.write_text(text, encoding="utf-8")
    return problems_in(document, repo)


def test_a_document_that_names_only_real_things_passes(repo):
    text = (
        "# Doc\n\nSee [other](other.md#a-part) and `src/pkg/real.py`,\n"
        "`real.py`, `pyproject.toml` and `src/pkg`.\n\n"
        "![alt](images/real.png)\n\n```\npython src\\pkg\\real.py\n```\n"
        "[here](#doc)\n"
    )
    assert check(repo, text) == []


def test_a_missing_picture_fails(repo):
    assert check(repo, "![alt](images/gone.png)\n")


def test_a_missing_picture_in_an_img_tag_fails(repo):
    assert check(repo, '<img src="images/gone.png" width="10">\n')


def test_a_missing_link_target_fails(repo):
    assert check(repo, "[x](gone.md)\n")


def test_a_missing_heading_fails(repo):
    assert check(repo, "[x](other.md#no-such-part)\n")
    assert check(repo, "[x](#no-such-part)\n")


def test_a_missing_path_in_a_code_span_fails(repo):
    assert check(repo, "Run `src/pkg/gone.py`.\n")
    assert check(repo, "Run `tools\\gone.py`.\n")


def test_a_missing_file_name_in_a_code_span_fails(repo):
    assert check(repo, "Edit `gone.py`.\n")


def test_a_missing_folder_in_a_code_span_fails(repo):
    assert check(repo, "Look in `src/gone`.\n")


def test_a_missing_path_in_a_code_block_fails(repo):
    assert check(repo, "```\npython tools\\gone.py\n```\n")


def test_build_output_names_are_not_checked(repo):
    text = "`dist\\installer\\Setup.exe` and `build\\x.txt` `.venv\\a.py`\n"
    assert check(repo, text) == []


@pytest.mark.parametrize("name", DELETED_NAMES)
def test_a_deleted_file_name_fails(repo, name):
    assert check(repo, f"Double-click {name}.\n")
