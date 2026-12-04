"""Only ``streammedic.figures`` rounds a figure for display.

A rule or a view that rounds or formats a number by itself (``round``,
a float format such as ``:.1f`` or ``:g``, true division, ``Decimal``)
fails here. The shape test does not hold this, so this test does.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parent.parent / "src" / "streammedic"
HOME = SOURCE / "figures.py"
# Modules that draw shapes or build paths and never show a figure; their
# arithmetic is pixels, angles and folders, so they are left out.
NOT_TEXT = {
    "assets/logo.py": "draws the logo",
    "window/switch.py": "draws the switch",
    "window/verdictlight.py": "draws the light",
    "window/workingmark.py": "draws the working mark",
    "window/theme.py": "colours and sizes",
    "powershell.py": "joins paths with /",
    "children.py": "waits in seconds; shows nothing",
}
# Format specs allowed outside the home, each with the reason.
ALLOWED_SPECS = {
    # The PowerShell time limit is a whole number of seconds set in
    # code; ``:g`` writes 30 as "30" and rounds nothing.
    ("powershell.py", "g"),
}
_FLOAT_TYPES = set("eEfFgGn%")


def _modules():
    return sorted(p for p in SOURCE.rglob("*.py") if p != HOME)


def faults(path: Path, root: Path = SOURCE) -> list[str]:
    """Each place in ``path`` that rounds or formats a figure itself."""
    name = path.relative_to(root).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        if isinstance(node, ast.FormattedValue) and node.format_spec:
            spec = "".join(
                part.value
                for part in node.format_spec.values
                if isinstance(part, ast.Constant)
            )
            kind = spec[-1:] if spec else ""
            precise = "." in spec or kind in _FLOAT_TYPES
            if precise and (name, kind) not in ALLOWED_SPECS:
                found.append(f"{name}:{line} formats {{:{spec}}}")
        if name in NOT_TEXT:
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("round", "format", "Decimal", "Fraction"):
                found.append(f"{name}:{line} calls {node.func.id}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            # A path joined with a folder name is not a figure.
            sides = (node.left, node.right)
            if not any(_is_text(side) for side in sides):
                found.append(f"{name}:{line} divides with /")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            if _is_text(node.left):
                found.append(f"{name}:{line} formats with %")
    return found


def _is_text(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def test_no_module_but_figures_rounds_a_figure():
    found = [fault for path in _modules() for fault in faults(path)]
    assert found == []


def test_every_left_out_module_exists():
    for name in NOT_TEXT:
        assert (SOURCE / name).is_file(), name


@pytest.mark.parametrize(
    "line",
    [
        "x = f'{free / size:.1f}%'",
        "x = round(free * 100 / size)",
        "x = f'{value:g} GB'",
        "x = f'{used:.0f}%'",
        "x = '%d%%' % used",
        "x = Decimal(free)",
    ],
)
def test_the_check_sees_a_figure_formatted_by_hand(tmp_path, line):
    rules = tmp_path / "rules"
    rules.mkdir()
    fake = rules / "fake.py"
    fake.write_text(line + "\n", encoding="utf-8")
    assert faults(fake, root=tmp_path)
