"""The README picture is made from invented records and scans nothing."""

import ast
import json
import os
import re
from pathlib import Path

import pytest
import test_views_agree as views
from builders import all_texts
from identities import HOME, SAM_VALUES

from streammedic import scan
from tools import make_readme_screenshot as picture

SCRIPT = Path(picture.__file__)
# Words whose use would mean the script asks Windows for anything.
SCANNING_NAMES = {"collect_all", "scan_pc", "run", "collectors"}
SCANNING_MODULES = {
    "subprocess",
    "streammedic.collectors",
    "streammedic.children",
}


def _this_pc() -> list[str]:
    """What identifies the PC the test runs on."""
    values = [
        os.environ.get("COMPUTERNAME"),
        os.environ.get("USERNAME"),
        Path.home().name,
        str(Path.home()),
    ]
    return [v for v in values if v]


def _records_text() -> str:
    answers = picture.invented_answers()
    return json.dumps([a.records for a in answers]).lower()


def _shown_text() -> str:
    report = scan.report_of(picture.invented_scan(), hidden=False)
    return "\n".join(t for r in report.results for t in all_texts(r)).lower()


def _identity_in(text: str, value: str) -> bool:
    """Whether the value stands in the text as a word of its own."""
    pattern = rf"\b{re.escape(value.lower())}\b"
    return re.search(pattern, text) is not None


@pytest.mark.parametrize("text", [_records_text, _shown_text])
def test_the_picture_inputs_hold_nothing_of_this_pc(text):
    held = text()
    forbidden = _this_pc() + list(SAM_VALUES) + [HOME]
    for value in forbidden:
        assert not _identity_in(held, value), "an identity is in the picture"


@pytest.mark.parametrize("value", [*SAM_VALUES, HOME])
def test_the_identity_check_fails_for_a_planted_identity(value):
    planted = f"a line before, {value.upper()} and a line after".lower()
    assert _identity_in(planted, value)
    assert not _identity_in("a line with example text", "sam")


def test_the_picture_has_all_four_checks_and_a_red_finding():
    report = scan.report_of(picture.invented_scan(), hidden=False)
    assert len(report.results) == 4
    assert all(r.findings for r in report.results)


def test_the_records_are_fixed():
    assert picture.invented_answers() == picture.invented_answers()


# --- the pictures show a state a default scan can show ---------------------


def _default_scan() -> scan.Scan:
    """The invented answers as a real scan at the fixture's time keeps them."""
    answers = picture.invented_answers()
    return scan.Scan(tuple(scan.CHECKS), answers, picture.SCAN_TIME)


def test_the_fixture_has_a_fixed_scan_time():
    assert picture.SCAN_TIME.utcoffset() is not None
    assert picture.invented_scan().taken == picture.SCAN_TIME


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
def test_the_picture_shows_what_the_default_view_shows(qapp, hidden):
    """The window the pictures are grabbed from, against the default view.

    The default view is text mode's, with "Show all results" off, of a
    scan taken at the fixture's time: what a person would see.
    """
    in_picture, _ = views.window_texts(qapp, picture.invented_scan(), hidden)
    by_default, _ = views.text_mode(_default_scan(), hidden)
    assert in_picture == by_default


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
def test_the_default_view_leaves_none_of_the_fixture_out(hidden):
    # Every finding in the fixture is recent enough for the default view,
    # so the pictures need no "Show all results" to be reachable.
    report = scan.report_of(_default_scan(), hidden).shown()
    assert [r.dropped for r in report.results] == [0] * len(report.results)
    assert all(r.findings for r in report.results)


def test_the_script_imports_nothing_that_scans():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    modules, names = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.add(node.module)
            modules.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Name):
            names.add(node.id)
    assert not modules & SCANNING_MODULES
    assert not names & SCANNING_NAMES
