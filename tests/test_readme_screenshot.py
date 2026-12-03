"""The README picture is made from invented records and scans nothing."""

import ast
import json
import os
import re
from pathlib import Path

import pytest
from builders import all_texts
from identities import HOME, SAM_VALUES

from pchealth import scan
from tools import make_readme_screenshot as picture

SCRIPT = Path(picture.__file__)
# Words whose use would mean the script asks Windows for anything.
SCANNING_NAMES = {"collect_all", "scan_pc", "run", "collectors"}
SCANNING_MODULES = {"subprocess", "pchealth.collectors", "pchealth.children"}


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


@pytest.mark.parametrize("text", [_records_text, _shown_text])
def test_the_picture_holds_nothing_of_this_pc(text):
    held = text()
    forbidden = _this_pc() + list(SAM_VALUES) + [HOME]
    for value in forbidden:
        found = re.search(rf"{re.escape(value.lower())}", held)
        assert not found, "an identity is in the picture"


def test_the_picture_has_all_four_checks_and_a_red_finding():
    report = scan.report_of(picture.invented_scan(), hidden=False)
    assert len(report.results) == 4
    assert all(r.findings for r in report.results)


def test_the_records_are_fixed():
    assert picture.invented_answers() == picture.invented_answers()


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
