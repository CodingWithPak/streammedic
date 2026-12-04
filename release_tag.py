"""Check a release tag against the version in ``pyproject.toml``.

A release workflow runs ``python -m release_tag "$TAG"`` with the tag read
from an environment variable. The tag is only ever text here: it is
compared and printed, never run. Exit code 0 means the tag is
``v`` plus the project's version; exit code 1 means it is not.
"""

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NUMBERS = r"[0-9]+\.[0-9]+\.[0-9]+"
TAG_FORM = re.compile(rf"v({NUMBERS})")
VERSION_FORM = re.compile(NUMBERS)
SHOWN_LIMIT = 60


def shown(text):
    """The text as a short quoted string with control characters escaped."""
    text = repr(text)
    if len(text) > SHOWN_LIMIT:
        text = text[:SHOWN_LIMIT] + "...'"
    return text


def release_tag_problem(tag, version):
    """Return a sentence saying what is wrong, or None when the tag fits."""
    if not VERSION_FORM.fullmatch(version):
        return (
            f"The project version {shown(version)} is not three"
            " dot-separated numbers, so no tag can match it."
        )
    found = TAG_FORM.fullmatch(tag)
    if found is None:
        return (
            f"The tag {shown(tag)} is not 'v' followed by three"
            f" dot-separated numbers; the project version is {version},"
            f" so the tag must be v{version}."
        )
    if found.group(1) != version:
        return (
            f"The tag {shown(tag)} does not match the project version"
            f" {version}; the tag must be v{version}."
        )
    return None


def release_tag_matches(tag, version):
    """True only when the tag is ``v`` plus the version, with nothing else."""
    return release_tag_problem(tag, version) is None


def project_version(root=ROOT):
    with (Path(root) / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: python -m release_tag <tag>")
        return 1
    problem = release_tag_problem(args[0], project_version())
    if problem is not None:
        print(problem)
        return 1
    print(f"The tag {args[0]} matches the project version.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
