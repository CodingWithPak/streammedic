"""A device's maker, from a fixed list, in the list's own spelling.

Windows reports a device's maker in its ``Manufacturer`` field, which a
driver package can fill with any text. In stream-safe mode that text is
never shown. It is only compared with the list below: on a match the
tool shows the list's spelling, otherwise no maker at all.

Matching ignores case and works on whole words: the field is split into
runs of letters and digits, and a maker matches when all of its words
appear in a row. "Intel Corporation - John's lab" gives "Intel";
"Intellectual" does not. When several makers appear, the first one in
the text wins.

Microsoft is not listed on purpose: on a device it nearly always names
a generic Windows driver, not the maker of the part. Values such as
"(Standard system devices)" or "Generic" match nothing, so they give no
maker either. Makers whose name is an everyday word are listed only
with their company word ("VIA Technologies", "Creative Technology").
"""

from __future__ import annotations

import re

# (spelling shown, spellings matched). Each matched spelling is in
# lower case, its words separated by single spaces.
MAKERS = (
    ("Intel", ("intel",)),
    ("AMD", ("amd", "advanced micro devices", "ati technologies")),
    ("NVIDIA", ("nvidia",)),
    ("Realtek", ("realtek",)),
    ("MediaTek", ("mediatek",)),
    ("Qualcomm", ("qualcomm", "atheros")),
    ("Broadcom", ("broadcom",)),
    ("Marvell", ("marvell",)),
    ("Logitech", ("logitech",)),
    ("Samsung", ("samsung",)),
    ("Western Digital", ("western digital", "wdc")),
    ("Seagate", ("seagate",)),
    ("Kingston", ("kingston",)),
    ("SanDisk", ("sandisk",)),
    ("Micron", ("micron",)),
    ("SK hynix", ("hynix",)),
    ("Toshiba", ("toshiba",)),
    ("Kioxia", ("kioxia",)),
    ("Corsair", ("corsair",)),
    ("Razer", ("razer",)),
    ("SteelSeries", ("steelseries",)),
    ("HyperX", ("hyperx",)),
    ("Elgato", ("elgato",)),
    ("Creative", ("creative technology", "creative labs")),
    ("Focusrite", ("focusrite",)),
    ("Wacom", ("wacom",)),
    ("Sony", ("sony",)),
    ("Nintendo", ("nintendo",)),
    ("8BitDo", ("8bitdo",)),
    ("Apple", ("apple inc", "apple computer")),
    ("ASUS", ("asus", "asustek")),
    ("Acer", ("acer",)),
    ("Dell", ("dell",)),
    ("HP", ("hp", "hewlett packard")),
    ("Lenovo", ("lenovo",)),
    ("MSI", ("msi", "micro star")),
    ("Gigabyte", ("gigabyte",)),
    ("ASMedia", ("asmedia",)),
    ("VIA", ("via technologies",)),
    ("Renesas", ("renesas",)),
    ("Texas Instruments", ("texas instruments",)),
    ("Silicon Labs", ("silicon labs", "silicon laboratories")),
    ("FTDI", ("ftdi", "future technology devices")),
    ("Prolific", ("prolific technology",)),
    ("Genesys Logic", ("genesys",)),
    ("Synaptics", ("synaptics",)),
    ("ELAN", ("elan microelectronics",)),
    ("Goodix", ("goodix",)),
    ("Canon", ("canon",)),
    ("Epson", ("epson",)),
    ("Brother", ("brother industries",)),
)

# Every spelling the tool can show, in table order.
MAKER_NAMES = tuple(name for name, _ in MAKERS)

# A word: a run of letters and digits (an underscore separates words).
_WORD = re.compile(r"[^\W_]+")


def _index() -> dict[str, tuple[tuple[tuple[str, ...], str], ...]]:
    """Matched spellings grouped by their first word, longest first."""
    by_first: dict[str, list[tuple[tuple[str, ...], str]]] = {}
    for name, spellings in MAKERS:
        for spelling in spellings:
            words = tuple(spelling.split())
            by_first.setdefault(words[0], []).append((words, name))
    return {
        first: tuple(sorted(entries, key=lambda e: -len(e[0])))
        for first, entries in by_first.items()
    }


_BY_FIRST_WORD = _index()


def maker_of(manufacturer: object) -> str | None:
    """The list's spelling of the first known maker in the text, or None.

    Nothing of ``manufacturer`` is returned: only a value from
    ``MAKER_NAMES`` or None.
    """
    if not isinstance(manufacturer, str):
        return None
    words = _WORD.findall(manufacturer.casefold())
    for start, word in enumerate(words):
        for spelling, name in _BY_FIRST_WORD.get(word, ()):
            if tuple(words[start : start + len(spelling)]) == spelling:
                return name
    return None
