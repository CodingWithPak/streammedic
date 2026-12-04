"""X5 (review round 6): names are compared by ASCII-only case folding."""

from __future__ import annotations

import itertools

from builders import app_crash, ok

from streammedic.rules import crashes

KELVIN = "K"
ASCII_NAME = "taskhostw.exe"
LOOK_ALIKE = "tas" + KELVIN + "hostw.exe"


def crash(name, day):
    return {**app_crash(name, day), "system": False}


def hidden_titles(records):
    result = crashes.evaluate(ok(records)).shown(hidden=True)
    return [item.title for item in result.findings]


def test_x5_look_alike_names_are_tallied_apart_in_any_order():
    records = [crash(ASCII_NAME, day) for day in (1, 2, 3)]
    records += [crash(LOOK_ALIKE, day) for day in (4, 5)]
    for order in itertools.permutations(range(5)):
        assert hidden_titles([records[i] for i in order]) == []


def test_x5_each_name_keeps_its_own_title_in_any_order():
    records = [crash(ASCII_NAME, day) for day in range(1, 6)]
    records += [crash(LOOK_ALIKE, day) for day in range(6, 11)]
    first = hidden_titles(records)
    assert hidden_titles(records[::-1]) == first
    assert "The program taskhostw.exe keeps crashing" in first
    assert "A program keeps crashing" in first
