"""Figures for display: the one place a number is rounded.

A figure starts as a fraction of two whole numbers read from Windows
(bytes, kilobytes). ``figure_of`` turns it into tenths of its display
unit once, with integer arithmetic and ties rounded half up, so no
binary float ever decides a tie. Every form shown comes from those
tenths: the one-decimal form writes them as they are, and the whole
form rounds them half up again. The whole form is therefore always the
rounding of the one-decimal form, so the two never disagree (18.5 GB
and "about 19 GB"; 2.5% and 3%).

Thresholds are never decided here: a rule compares the raw whole
numbers, and only then asks for a figure to show.
"""

from __future__ import annotations

from dataclasses import dataclass

# Bytes in the "GB" the program shows: Windows' own gigabyte, 1024**3.
GIB = 1024**3
_TENTHS = 10


def _half_up(numerator: int, denominator: int) -> int:
    """``numerator / denominator`` rounded half up, in whole numbers only."""
    quotient, remainder = divmod(numerator, denominator)
    return quotient + (1 if 2 * remainder >= denominator else 0)


@dataclass(frozen=True)
class Figure:
    """A figure fixed to whole tenths of its display unit."""

    tenths: int

    def one_decimal(self) -> str:
        """The exact form, always one decimal: ``2.5``, ``18.0``."""
        whole, tenth = divmod(self.tenths, _TENTHS)
        return f"{whole}.{tenth}"

    def trimmed(self) -> str:
        """The exact form without a trailing ``.0``: ``18.5``, ``500``."""
        text = self.one_decimal()
        return text[:-2] if text.endswith(".0") else text

    def whole(self) -> int:
        """The coarse form: the tenths rounded half up to a whole unit."""
        return _half_up(self.tenths, _TENTHS)


def figure_of(numerator: int, denominator: int) -> Figure:
    """The figure ``numerator / denominator`` display units, to tenths.

    Takes two whole numbers, a part of at least 0 and a whole above 0,
    and rounds half up to the nearest tenth. Anything else raises
    ``ValueError``: a rule checks its figures before it shows them.
    """
    for value in (numerator, denominator):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError("a figure is made of whole numbers")
    if numerator < 0 or denominator <= 0:
        raise ValueError("a figure needs a part >= 0 and a whole > 0")
    return Figure(_half_up(numerator * _TENTHS, denominator))


def percent_of(part: int, whole: int) -> Figure:
    """``part`` as a percentage of ``whole``."""
    return figure_of(part * 100, whole)


def gigabytes(size_bytes: int) -> Figure:
    """A size in bytes, in the gigabytes Windows shows (1024**3 bytes)."""
    return figure_of(size_bytes, GIB)
