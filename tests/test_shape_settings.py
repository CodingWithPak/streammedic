"""The shape test's settings keep up with the code (ticket 34).

``shape_test.py`` names the window module by module, leaving out the
theme, which holds no words a user reads. These tests fail when a
window module is added without being named there, and when the theme
starts to hold anything but colours, sizes, face names and the style
sheet.
"""

from __future__ import annotations

import ast
from pathlib import Path

import shape_test

WINDOW = Path(__file__).resolve().parent.parent / "src" / "pchealth" / "window"
# The theme's names a long string may be bound to; nothing else.
THEME_TEXTS = {"STYLE", "TITLE_FACES", "HEADING_FACES", "BODY_FACES"}


def test_every_window_module_but_the_theme_is_a_view():
    on_disk = {
        f"pchealth.window.{path.stem}"
        for path in WINDOW.glob("*.py")
        if path.stem not in ("__init__", "theme")
    }
    named = {
        view for view in shape_test.VIEWS if view.startswith("pchealth.window")
    }
    assert named == on_disk


def test_the_window_package_file_holds_only_its_docstring():
    tree = ast.parse((WINDOW / "__init__.py").read_bytes())
    assert len(tree.body) == 1 and isinstance(tree.body[0], ast.Expr)


def _long_strings(tree):
    """(line, text) of every string of MIN_WORDS words or more."""
    return {
        (line, text)
        for line, text in shape_test.string_literals(tree)
        if shape_test.fold(text)[1] >= shape_test.MIN_WORDS
    }


def test_the_theme_holds_long_strings_only_in_its_style_and_faces():
    tree = ast.parse((WINDOW / "theme.py").read_bytes())
    allowed = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and all(
            isinstance(target, ast.Name) and target.id in THEME_TEXTS
            for target in node.targets
        ):
            allowed |= _long_strings(node)
    assert allowed and _long_strings(tree) == allowed
