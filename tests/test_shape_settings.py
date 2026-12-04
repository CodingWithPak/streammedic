"""The shape test's settings keep up with the code (ticket 34).

Every module under ``src/streammedic`` is named exactly once: as core or
view in ``shape_test.py``, or in ``NEITHER`` below with the reason it is
neither. A new module that is in none of the three lists fails, so a
new view cannot slip past rules 1 and 3. The theme, left out of the
views, may hold no long string but its style sheet and face names.
"""

from __future__ import annotations

import ast
from pathlib import Path

import shape_test

SOURCE = Path(__file__).resolve().parent.parent / "src"
WINDOW = SOURCE / "streammedic" / "window"

# Modules that are neither core nor view. A package's ``__init__`` is
# written as ``package.__init__``; any other name covers its submodules.
NEITHER = {
    "streammedic.__init__": "The package file: its docstring only.",
    "streammedic.window.__init__": (
        "The window package file: its docstring only."
    ),
    "streammedic.window.theme": (
        "Colours, sizes, face names and the Qt style sheet; no words a "
        "user reads (held by the theme test below)."
    ),
    "streammedic.assets": (
        "A developer's tool that redraws the logo files; not part of "
        "what the program shows."
    ),
}
# The theme's names a long string may be bound to; nothing else.
THEME_TEXTS = {"STYLE", "TITLE_FACES", "HEADING_FACES", "BODY_FACES"}


def _module_names() -> list[str]:
    """Every module under src/streammedic, a package file as pkg.__init__."""
    return sorted(
        ".".join(path.relative_to(SOURCE).with_suffix("").parts)
        for path in (SOURCE / "streammedic").rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _covers(entry: str, module: str) -> bool:
    return module == entry or module.startswith(entry + ".")


def _lists():
    return {
        "CORE": tuple(shape_test.CORE),
        "VIEWS": tuple(shape_test.VIEWS),
        "NEITHER": tuple(NEITHER),
    }


def test_every_module_is_core_view_or_neither_exactly_once():
    lists = _lists()
    wrong = []
    for module in _module_names():
        homes = [
            f"{name} ({entry})"
            for name, entries in lists.items()
            for entry in entries
            if _covers(entry, module)
        ]
        if len(homes) != 1:
            wrong.append(f"{module}: in {homes or 'none'}")
    assert not wrong, (
        "Name each module once in CORE or VIEWS (tests/shape_test.py) or "
        "in NEITHER (tests/test_shape_settings.py):\n" + "\n".join(wrong)
    )


def test_every_neither_entry_names_a_module_with_a_reason():
    modules = _module_names()
    for entry, reason in NEITHER.items():
        assert reason.strip(), entry
        assert any(_covers(entry, module) for module in modules), entry


def test_the_package_files_in_neither_hold_only_their_docstring():
    for entry in NEITHER:
        if entry.endswith(".__init__"):
            path = SOURCE.joinpath(*entry.split(".")).with_suffix(".py")
            tree = ast.parse(path.read_bytes())
            assert len(tree.body) == 1, entry
            assert isinstance(tree.body[0], ast.Expr), entry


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
