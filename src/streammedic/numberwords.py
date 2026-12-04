"""Small numbers as words: "One", "Two" ... "Ten", then digits.

Its own module so the model, the rules and the verdict can all use it
without importing one another.
"""

from __future__ import annotations

_NUMBER_WORDS = (
    "No",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
)


def count_words(count: int) -> str:
    """A small number as a word, a larger one as digits."""
    return _NUMBER_WORDS[count] if count < len(_NUMBER_WORDS) else str(count)
