"""One matching rule for the fixed name lists (ticket 32).

The services list, the program list and the program-kind sort each
decide whether a name is in a fixed list: plain ASCII only, compared in
lower case. These tests hold the three places to the same answers on the
same inputs, and fail if either list module grows its own copy of the
rule again.
"""

from __future__ import annotations

import ast
import inspect

import pytest

from streammedic import programkind, servicenames

SERVICE = "ActiveX Installer (AxInstSV)"
PROGRAM = "audiodg.exe"
# Cyrillic small a: looks like the ASCII letter, is not ASCII.
LOOK_ALIKE_A = chr(0x430)


def _service_listed(name: object) -> bool:
    return servicenames.known_service(name) == SERVICE


def _program_listed(name: object) -> bool:
    return programkind.known_program(name) == PROGRAM


def _kind_listed(name: object) -> bool:
    kind = programkind.kind_of(name, True)
    return kind is programkind.Kind.WINDOWS


PLACES = {
    "service": (_service_listed, SERVICE),
    "program": (_program_listed, PROGRAM),
    "kind": (_kind_listed, PROGRAM),
}

# (label, how to build the input from the listed name, expected: listed?)
TABLE = (
    ("exact", lambda n: n, True),
    ("upper case", lambda n: n.upper(), True),
    ("mixed case", lambda n: n.swapcase(), True),
    ("leading space", lambda n: " " + n, False),
    ("trailing space", lambda n: n + " ", False),
    ("look-alike letter", lambda n: n.replace("a", LOOK_ALIKE_A, 1), False),
    (
        "look-alike letter, upper case",
        lambda n: n.upper().replace("A", LOOK_ALIKE_A.upper(), 1),
        False,
    ),
    ("empty", lambda n: "", False),
    ("not in the list", lambda n: "Zq Invented Name", False),
)


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("label,build,expected", TABLE)
def test_table_every_place_gives_the_same_answer(
    place, label, build, expected
):
    listed, name = PLACES[place]
    assert listed(build(name)) is expected, (place, label)


@pytest.mark.parametrize("place", ("service", "program"))
def test_not_text_is_not_listed(place):
    listed, _ = PLACES[place]
    for value in (None, 7, b"audiodg.exe", ["audiodg.exe"]):
        assert listed(value) is False


def test_the_list_spelling_comes_back_whatever_the_case():
    assert servicenames.known_service(SERVICE.upper()) == SERVICE
    assert programkind.known_program("AUDIODG.EXE") == PROGRAM


def test_the_one_function_itself():
    from streammedic import listmatch

    assert listmatch.ascii_lower("AbC") == "abc"
    assert listmatch.ascii_lower("") == ""
    assert listmatch.ascii_lower(" a") == " a"
    assert listmatch.ascii_lower("a" + LOOK_ALIKE_A) is None
    assert listmatch.ascii_lower(None) is None
    assert listmatch.ascii_lower(5) is None


class _Uses(ast.NodeVisitor):
    """Collect (enclosing function, attribute) for case and ASCII calls."""

    def __init__(self) -> None:
        self.found: list[tuple[str, str]] = []
        self._stack = ["<module>"]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr in ("isascii", "lower", "casefold", "upper"):
            self.found.append((self._stack[-1], node.attr))
        self.generic_visit(node)


def _rule_uses(module) -> list[tuple[str, str]]:
    """Where the module lowers case or tests for ASCII."""
    visitor = _Uses()
    visitor.visit(ast.parse(inspect.getsource(module)))
    return visitor.found


def test_listmatch_imports_nothing_from_the_program():
    from streammedic import listmatch

    tree = ast.parse(inspect.getsource(listmatch))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.module in ("__future__", "collections.abc")
        assert not isinstance(node, ast.Import)


def test_list_modules_keep_no_copy_of_the_rule():
    # The only case change left outside listmatch is the folder path in
    # programkind.in_system_folder, which is not a list name.
    assert _rule_uses(servicenames) == []
    assert _rule_uses(programkind) == [("in_system_folder", "lower")]


def test_a_non_ascii_listed_name_is_refused_when_the_table_is_built():
    from streammedic import listmatch

    with pytest.raises(ValueError):
        listmatch.lower_table(["ok", "n" + LOOK_ALIKE_A])


def test_a_letter_that_folds_to_ascii_in_lower_case_is_not_listed():
    # The Kelvin sign lower-cases to a plain k, so only the ASCII test
    # keeps it from standing in for the listed letter.
    kelvin = chr(0x212A)
    assert kelvin.lower() == "k"
    service = next(n for n in servicenames.KNOWN_SERVICES if "k" in n)
    program = next(n for n in programkind.KNOWN_PROGRAMS if "k" in n)
    assert servicenames.known_service(service) == service
    assert programkind.known_program(program) == program
    assert servicenames.known_service(service.replace("k", kelvin)) is None
    assert programkind.known_program(program.replace("k", kelvin)) is None
    component = next(n for n in programkind.WINDOWS_COMPONENTS if "k" in n)
    kind = programkind.kind_of(component.replace("k", kelvin), True)
    assert kind is programkind.Kind.APPLICATION
