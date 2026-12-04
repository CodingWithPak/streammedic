"""The words for a device shown by maker and kind: "a MediaTek Bluetooth
adapter", "2 USB devices", "an unidentified device".

Every word comes from ``devicekind`` and ``devicemaker``; the only
other characters are a count, an article and spaces. ``every_text``
lists every label these tables can make, so a test can check that a
shown label is one of them.
"""

from __future__ import annotations

from streammedic.devicekind import ALL_KINDS, OTHER, Kind
from streammedic.devicemaker import MAKER_NAMES

UNIDENTIFIED = Kind("unidentified device", "unidentified devices")

# First words that are read with "an" although they start with a
# consonant letter (spoken as a letter name, such as "an HP"), in
# lower case. Words starting with a vowel letter take "an" too, except
# those in _A_WORDS.
_AN_WORDS = frozenset({"8bitdo", "ftdi", "hp", "msi", "nvidia", "sk"})
_A_WORDS = frozenset({"usb"})


def label(kind: Kind, maker: str | None, count: int = 1) -> str:
    """Maker and kind, singular for one device and plural for more."""
    if kind is OTHER and maker is None:
        kind = UNIDENTIFIED
    noun = kind.one if count == 1 else kind.many
    return f"{maker} {noun}" if maker else noun


def _article(text: str) -> str:
    first = text.split(" ", 1)[0].lower()
    if first in _AN_WORDS:
        return "an"
    if first and first[0] in "aeiou" and first not in _A_WORDS:
        return "an"
    return "a"


def phrase(kind: Kind, maker: str | None, count: int = 1) -> str:
    """The label with "a" or "an" for one device, the count for more."""
    text = label(kind, maker, count)
    if count == 1:
        return f"{_article(text)} {text}"
    return f"{count} {text}"


def every_text() -> frozenset[str]:
    """Every label the tables can make, singular and plural."""
    return frozenset(
        label(kind, maker, count)
        for kind in ALL_KINDS
        for maker in (*MAKER_NAMES, None)
        for count in (1, 2)
    )
