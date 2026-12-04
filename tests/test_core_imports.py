"""The model and the verdict share number words without a hidden loop.

Ticket 34: ``model`` used to import ``verdict.count_words`` inside a
function, and ``verdict`` imports ``model``. The helper now lives in
``numberwords``, which imports neither, and no core module imports
anything inside a function.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parent.parent / "src" / "streammedic"


def _imports(path: Path):
    """(line, module, inside a function) for every import in ``path``."""
    tree = ast.parse(path.read_bytes(), filename=path.name)
    inside = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inside.update(id(inner) for inner in ast.walk(node))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            yield node.lineno, node.module or "", id(node) in inside
        elif isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, id(node) in inside


@pytest.mark.parametrize(
    "relative",
    ["model.py", "numberwords.py", "rules/disk_memory.py"],
)
def test_no_import_of_the_verdict(relative):
    found = [
        line
        for line, module, _ in _imports(SOURCE / relative)
        if module == "streammedic.verdict"
    ]
    assert found == []


def test_the_model_imports_nothing_inside_a_function():
    found = [
        line for line, _, inside in _imports(SOURCE / "model.py") if inside
    ]
    assert found == []


def test_number_words_import_no_other_module_of_the_tool():
    found = [
        module
        for _, module, _ in _imports(SOURCE / "numberwords.py")
        if module.startswith("streammedic")
    ]
    assert found == []
