"""Displayed figures against an independent exact calculation.

Every expected figure here is worked out in the test with ``Decimal``
and ``ROUND_HALF_UP`` from the raw whole numbers, never by calling the
program's own rounding. Each form is rounded once, from the exact
value, to the precision it is shown at: the whole form is not the
rounding of the one-decimal form (9.46% shows "9.5%" and "9%"). The
cases lean on ties and on values just under and just over a half unit
at both precisions: the places a binary float, half-to-even rounding
or rounding twice gets wrong.
"""

from __future__ import annotations

import random
from decimal import ROUND_HALF_UP, Decimal, localcontext

import pytest
import test_scan
import test_views_agree as views
from builders import memory, ok, volume

from streammedic import figures, scan
from streammedic.model import Severity
from streammedic.rules import disk_memory

GIB = 1024**3
TENTH = Decimal("0.1")
WHOLE = Decimal("1")


def exact(part: int, whole: int, unit: int = 1) -> Decimal:
    """``part / whole`` in units of ``unit``, with no rounding to speak of."""
    with localcontext() as context:
        context.prec = 60
        return Decimal(part) * unit / Decimal(whole)


def half_up(value: Decimal, step: Decimal) -> Decimal:
    return value.quantize(step, rounding=ROUND_HALF_UP)


def expected(part: int, whole: int, unit: int = 1) -> tuple[str, str]:
    """The one-decimal form and the whole form of a figure.

    Each is the exact value rounded half up once, to its own precision.
    """
    value = exact(part, whole, unit)
    return str(half_up(value, TENTH)), str(half_up(value, WHOLE))


def trim(text: str) -> str:
    return text[:-2] if text.endswith(".0") else text


def lines(size: int, free: int) -> tuple[str, str]:
    """The free-space Found line with hiding on, then with hiding off."""
    result = disk_memory.evaluate(ok([volume("C", size, free)]))
    (on,) = result.shown(hidden=True).findings
    (off,) = result.shown(hidden=False).findings
    return on.found, off.found


def drive_lines(size: int, free: int) -> tuple[str, str]:
    """What the rule should say, from the independent calculation."""
    percent, percent_whole = expected(free, size, 100)
    gib_free, gib_free_whole = expected(free, GIB)
    gib_size, _ = expected(size, GIB)
    on = f"Drive C: has {percent_whole}% free (about {gib_free_whole} GB)."
    off = (
        f"Drive C: has {percent}% free "
        f"({trim(gib_free)} GB of {trim(gib_size)} GB)."
    )
    return on, off


def memory_line(total_kb: int, free_kb: int) -> str | None:
    result = disk_memory.evaluate(ok([memory(total_kb, free_kb)]))
    shown = [f.found for f in result.shown(hidden=True).findings]
    assert shown == [f.found for f in result.shown(hidden=False).findings]
    return shown[0] if shown else None


# --- the named ties, in both modes --------------------------------------


@pytest.mark.parametrize(
    ("size", "free", "on", "off"),
    [
        # 2.5% free: half-to-even showed "2%".
        (
            1000 * GIB,
            25 * GIB,
            "Drive C: has 3% free (about 25 GB).",
            "Drive C: has 2.5% free (25 GB of 1000 GB).",
        ),
        # 3.5% free.
        (
            200 * GIB,
            7 * GIB,
            "Drive C: has 4% free (about 7 GB).",
            "Drive C: has 3.5% free (7 GB of 200 GB).",
        ),
        # 18.5 GB free, and 9.25% free: a float showed "9.2%".
        (
            200 * GIB,
            37 * GIB // 2,
            "Drive C: has 9% free (about 19 GB).",
            "Drive C: has 9.3% free (18.5 GB of 200 GB).",
        ),
        # 18.46 GB: "18.5 GB" to a tenth, "about 18 GB" to a whole.
        (
            1000 * GIB,
            1846 * GIB // 100,
            "Drive C: has 2% free (about 18 GB).",
            "Drive C: has 1.8% free (18.5 GB of 1000 GB).",
        ),
    ],
)
def test_free_space_ties_round_half_up_in_both_modes(size, free, on, off):
    assert drive_lines(size, free) == (on, off)
    assert lines(size, free) == (on, off)


# A drive of 10000 GB, so a whole number of GB free is an exact percent
# to two places: 945 GB free is exactly 9.45% free.
@pytest.mark.parametrize(
    ("free_gb", "percent_on", "percent_off"),
    [
        (944, "9", "9.4"),
        (945, "9", "9.5"),
        (946, "9", "9.5"),
        (949, "9", "9.5"),
        (950, "10", "9.5"),
        (954, "10", "9.5"),
        (955, "10", "9.6"),
    ],
    ids=["9.44", "9.45", "9.46", "9.49", "9.5", "9.54", "9.55"],
)
def test_each_percent_form_is_rounded_once_from_the_exact_value(
    free_gb, percent_on, percent_off
):
    size, free = 10000 * GIB, free_gb * GIB
    on = f"Drive C: has {percent_on}% free (about {free_gb} GB)."
    off = f"Drive C: has {percent_off}% free ({free_gb} GB of 10000 GB)."
    assert drive_lines(size, free) == (on, off)
    assert lines(size, free) == (on, off)


# 18.45 GB is not a whole number of bytes, so it is met from both sides.
@pytest.mark.parametrize(
    ("free", "about", "exact_gb"),
    [
        (1844 * GIB // 100, "18", "18.4"),
        (1845 * GIB // 100, "18", "18.4"),
        (-(-1845 * GIB // 100), "18", "18.5"),
        (1846 * GIB // 100, "18", "18.5"),
        (37 * GIB // 2, "19", "18.5"),
    ],
    ids=["18.44", "just-under-18.45", "just-over-18.45", "18.46", "18.5"],
)
def test_each_size_form_is_rounded_once_from_the_exact_value(
    free, about, exact_gb
):
    size = 1000 * GIB
    on, off = lines(size, free)
    assert on.endswith(f"(about {about} GB).")
    assert off.endswith(f"({exact_gb} GB of 1000 GB).")
    assert (on, off) == drive_lines(size, free)


@pytest.mark.parametrize(
    ("total", "free", "shown"),
    [
        (1000, 495, "51"),
        (1000, 485, "52"),
        (10000, 956, "90"),
        (10000, 955, "90"),
        (10000, 954, "90"),
        (10000, 951, "90"),
        (1000, 95, "91"),
        (1000, 85, "92"),
    ],
    ids=["50.5", "51.5", "90.44", "90.45", "90.46", "90.49", "90.5", "91.5"],
)
def test_memory_in_use_ties_round_half_up(total, free, shown):
    _, whole = expected(total - free, total, 100)
    assert whole == shown
    text = f"{shown}% of the PC's memory was in use during the scan."
    # 50.5% and 51.5% are under the warning, so the finding is built
    # directly; above 90% the rule itself shows it.
    assert disk_memory._memory_finding(total, free).found == text
    if (total - free) * 100 > total * disk_memory.MEMORY_WARN_PERCENT:
        assert memory_line(total, free) == text


def test_many_drives_agree_with_the_exact_calculation():
    pick = random.Random(45)
    sizes = [GIB * n for n in (1, 7, 64, 200, 256, 500, 1000, 2000)]
    sizes += [pick.randrange(GIB, 4096 * GIB) for _ in range(40)]
    checked = 0
    for size in sizes:
        limit = size * disk_memory.FREE_WARN_PERCENT // 100
        frees = {0, limit - 1, size // 40, (size // 1000) * 25}
        frees |= {pick.randrange(0, limit) for _ in range(25)}
        for free in sorted(f for f in frees if 0 <= f * 100 < size * 10):
            assert lines(size, free) == drive_lines(size, free), (size, free)
            checked += 1
    assert checked > 500


def test_both_views_show_the_figure_the_rule_made(qapp):
    checks = test_scan.fake_checks(
        disk=ok([volume("C", 1000 * GIB, 25 * GIB), memory(1000, 95)])
    )
    finished = scan.Scan(checks, scan.collect_all(checks))
    for hidden in (True, False):
        in_window, _ = views.window_texts(qapp, finished, hidden)
        in_text, _ = views.text_mode(finished, hidden)
        assert in_window == in_text
        on, off = drive_lines(1000 * GIB, 25 * GIB)
        assert (on if hidden else off) in in_text
        assert memory_line(1000, 95) in in_text


# --- the figure function itself ------------------------------------------


@pytest.mark.parametrize(
    ("part", "whole", "decimal", "whole_form"),
    [
        (1, 20, "0.1", "0"),  # 0.05 is a tie: up
        (1, 21, "0.0", "0"),
        (49, 20, "2.5", "2"),  # 2.45: a tenth up, the whole down
        (99, 40, "2.5", "2"),  # 2.475
        (489, 200, "2.4", "2"),  # 2.445
        (473, 50, "9.5", "9"),  # 9.46
        (19, 2, "9.5", "10"),  # 9.5 is a tie: up
        (0, 7, "0.0", "0"),
        (7, 7, "1.0", "1"),
    ],
)
def test_figure_of_rounds_each_form_once_half_up(
    part, whole, decimal, whole_form
):
    figure = figures.figure_of(part, whole)
    assert (figure.one_decimal(), str(figure.whole())) == (decimal, whole_form)
    assert expected(part, whole) == (decimal, whole_form)


@pytest.mark.parametrize(
    ("part", "whole"),
    [(1.5, 2), (1, 2.0), (True, 2), (-1, 2), (1, 0), (1, -3), ("1", 2)],
)
def test_figure_of_takes_only_whole_numbers_it_can_show(part, whole):
    with pytest.raises(ValueError):
        figures.figure_of(part, whole)


def test_trimmed_drops_only_a_trailing_zero_tenth():
    assert figures.figure_of(500, 1).trimmed() == "500"
    assert figures.figure_of(37, 2).trimmed() == "18.5"
    assert figures.figure_of(1000, 10).trimmed() == "100"


# --- thresholds are decided on the exact value ----------------------------


def level(size: int, free: int):
    result = disk_memory.evaluate(ok([volume("C", size, free)]))
    severities = [f.severity for f in result.findings]
    return severities[0] if severities else None


@pytest.mark.parametrize(
    ("percent", "under", "at_or_over"),
    [
        (disk_memory.FREE_WARN_PERCENT, Severity.WARN, None),
        (disk_memory.FREE_BAD_PERCENT, Severity.BAD, Severity.WARN),
    ],
)
def test_free_space_level_follows_the_exact_value_at_each_edge(
    percent, under, at_or_over
):
    size = 1000 * GIB
    edge = size * percent // 100
    assert level(size, edge - 1) is under
    assert level(size, edge) is at_or_over
    assert level(size, edge + 1) is at_or_over


@pytest.mark.parametrize(
    "percent",
    [disk_memory.FREE_WARN_PERCENT, disk_memory.FREE_BAD_PERCENT],
)
def test_just_under_a_free_space_edge_shows_the_edge_figure(percent):
    """What is shown when the exact value is under an edge but rounds to it.

    One byte under 10% shows "10% free" and "10.0% free" under the
    warning; one byte under 5% shows "5% free" and "5.0% free" under
    the problem, as a drive at exactly 5% does under the warning. Each
    form is rounded once from the exact value, and both round up to the
    edge. The wording is kept until the owner rules on it (ticket 45).
    """
    size = 1000 * GIB
    on, off = lines(size, size * percent // 100 - 1)
    assert f" has {percent}% free " in on
    assert f" has {percent}.0% free " in off


def test_memory_level_follows_the_exact_value_at_its_edge():
    edge = disk_memory.MEMORY_WARN_PERCENT
    total = 1_000_000
    used_at_edge = total * edge // 100
    assert memory_line(total, total - used_at_edge) is None
    just_over = memory_line(total, total - used_at_edge - 1)
    # Just over 90% shows "90%": the level says nearly full, the figure
    # says 90, and the warning is for anything above 90.
    assert (
        just_over == f"{edge}% of the PC's memory was in use during the scan."
    )
