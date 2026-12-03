"""The one rule for matching a name against a fixed list.

A name can match only when it is a plain ASCII text, and it is compared
in lower case. A look-alike letter from another alphabet therefore never
stands in for a listed one. This module imports nothing from the window,
the rules or the collectors, and it reads nothing.
"""

from __future__ import annotations

from collections.abc import Iterable


def ascii_lower(name: object) -> str | None:
    """``name`` in lower case, or None when it is not a plain ASCII text."""
    if not isinstance(name, str) or not name.isascii():
        return None
    return name.lower()


def lower_table(names: Iterable[str]) -> dict[str, str]:
    """Each listed name under its lower-case key, keeping its spelling."""
    table = {}
    for name in names:
        key = ascii_lower(name)
        if key is None:
            raise ValueError("a listed name must be plain ASCII text")
        table[key] = name
    return table


def listed_spelling(name: object, table: dict[str, str]) -> str | None:
    """The table's spelling of ``name``, or None if it is not listed."""
    key = ascii_lower(name)
    if key is None:
        return None
    return table.get(key)
