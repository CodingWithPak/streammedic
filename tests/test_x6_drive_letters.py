"""X6 (review round 6): a volume with an invalid letter is still checked."""

from __future__ import annotations

import pytest
from builders import ok, volume

from streammedic.rules import disk_memory


def test_x6_an_invalid_letter_is_called_a_drive():
    records = [volume("C", 1000, 900), volume("CD", 1000, 10)]
    result = disk_memory.evaluate(ok(records))
    titles = [item.title for item in result.shown(hidden=True).findings]
    assert titles == ["A drive is almost full"]
    shown = [item.title for item in result.shown(hidden=False).findings]
    assert shown == ["A drive is almost full"]


@pytest.mark.parametrize("letter", ["", 7, None, "CD", "1"])
def test_x6_a_volume_with_no_valid_letter_stays_in_the_check(letter):
    record = {"kind": "volume", "letter": letter, "size": 1000, "free": 1}
    (item,) = disk_memory.evaluate(ok([record])).findings
    assert item.title == "A drive is almost full"
