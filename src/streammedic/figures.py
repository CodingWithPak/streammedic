"""Figures for display: the one place a number is rounded.

A figure starts as a fraction of two whole numbers read from Windows
(bytes, kilobytes), and ``Figure`` keeps that exact fraction. Each form
shown is rounded once, from the exact fraction, to the precision it is
shown at, with integer arithmetic and ties rounded half up, so no
binary float ever decides a tie. The one-decimal form and the whole
form are each correct for their own precision; neither is made from
the other, so a value is never rounded twice (9.46% shows "9.5%" and
"9%", not "10%").

Thresholds are never decided here: a rule compares the raw whole
numbers, and only then asks for a figure to show. What is decided
here, beside the rounding, is whether a shown figure hides that the
exact value is under an edge (4.6% shown as "5%" against an edge of
5%), so the rule can say "just under".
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
    """The exact figure ``numerator / denominator`` display units.

    Takes two whole numbers, a part of at least 0 and a whole above 0.
    Anything else raises ``ValueError``: a rule checks its figures
    before it shows them.
    """

    numerator: int
    denominator: int

    def __post_init__(self) -> None:
        for value in (self.numerator, self.denominator):
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError("a figure is made of whole numbers")
        if self.numerator < 0 or self.denominator <= 0:
            raise ValueError("a figure needs a part >= 0 and a whole > 0")

    def one_decimal(self) -> str:
        """The exact value to the nearest tenth: ``2.5``, ``18.0``."""
        tenths = _half_up(self.numerator * _TENTHS, self.denominator)
        whole, tenth = divmod(tenths, _TENTHS)
        return f"{whole}.{tenth}"

    def trimmed(self) -> str:
        """The one-decimal form without a trailing ``.0``: ``18.5``."""
        text = self.one_decimal()
        return text[:-2] if text.endswith(".0") else text

    def whole(self) -> int:
        """The exact value to the nearest whole unit: 9.46 gives 9."""
        return _half_up(self.numerator, self.denominator)

    def whole_just_under(self, edge: int) -> bool:
        """Whether the value is under ``edge`` but ``whole()`` shows it.

        4.5 against 5 is just under (it shows 5); 4.4 and 5 are not.
        """
        return self._just_under(edge, 1)

    def one_decimal_just_under(self, edge: int) -> bool:
        """Whether the value is under ``edge`` but ``one_decimal()`` shows it.

        4.95 against 5 is just under (it shows 5.0); 4.9 and 5 are not.
        """
        return self._just_under(edge, _TENTHS)

    def _just_under(self, edge: int, steps: int) -> bool:
        """Under ``edge`` exactly, yet ``edge`` when rounded to 1/steps.

        Both sides are compared as whole numbers, so a figure that only
        looks equal to the edge after rounding is told apart from one
        that is.
        """
        under = self.numerator < edge * self.denominator
        shown = _half_up(self.numerator * steps, self.denominator)
        return under and shown == edge * steps


def figure_of(numerator: int, denominator: int) -> Figure:
    """The figure ``numerator / denominator`` display units (see Figure)."""
    return Figure(numerator, denominator)


def percent_of(part: int, whole: int) -> Figure:
    """``part`` as a percentage of ``whole``."""
    return figure_of(part * 100, whole)


def gigabytes(size_bytes: int) -> Figure:
    """A size in bytes, in the gigabytes Windows shows (1024**3 bytes)."""
    return figure_of(size_bytes, GIB)
