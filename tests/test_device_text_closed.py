"""Stream-safe device text comes only from the code's own tables (ticket 8).

Hiding device names by pattern could not be proven complete, so with
hiding on a device is described by its kind (from the class and the
bus) and its maker (from the manufacturer, matched against a fixed
list). The proof here is by construction: every finding the devices
rule can produce from clean, table-made inputs is collected into a
finite set, and the findings made from generated hostile records must
all be members of that set. A hostile record can choose which member
it gets, never what a member says.
"""

from __future__ import annotations

import functools
import itertools
import random

from builders import device, ok

from streammedic import devicekind, devicemaker, devicetext
from streammedic.rules import devices

BACKSLASH = chr(92)

# Problem values tried for both the clean and the hostile records. The
# problem code is a number Windows reports; it is not free text.
PROBLEMS = (None, 0, 10, 22, 28, 31, 43, 19, "CM_PROB_FAILED_ADD", "junk")
# One bus of each sort the kind rule tells apart: the PC's own radio
# bus, a Bluetooth bus, and none.
CLEAN_BUSES = ("USB", "BTHENUM", None)
COUNTS = (1, 2)
# Problem values no clean record has: long digit runs, numbers out of
# range and other shapes. They may not add a number to the text.
ODD_PROBLEMS = ("472910", 10**12, -5, 100, " 31 ", "0x1F", 31.0, True)

# The numeric code the collector reads, clean and not. Only a whole
# number Windows documents may reach the text; the rest is "no code".
CODES = (None, 0, 10, 22, 28, 31, 43, 19, 57)
ODD_CODES = (58, -1, 10**12, "31", "472910", 31.0, True, ["31"])

PIECES = (
    # account names and the like
    "Robin",
    "robin.smith@example.com",
    BACKSLASH.join(["EXAMPLE", "robin"]),
    "O'Brien",
    "Robin's Headphones",
    "User: robin",
    # addresses
    "192.0.2.44",
    "IP_192.0.2.44",
    "2001:db8::1",
    "fe80::1%12",
    "IP::ffff:0a00:002a",
    "00:1A:2B:3C:4D:5E",
    # serials
    "S/N: Q7M4X9",
    "S/N NO-472910",
    "4C4C4544-0042-3510-8051-B4C04F4A4E32",
    "PROGRA~1",
    # markup
    "<b>bold</b>",
    "<img src=x onerror=alert(1)>",
    "&amp;",
    "[url=x]y[/url]",
    "**strong**",
    # control and layout characters
    "\x1b[2J",
    "\r\n",
    "\x00",
    "‮",
    "​",
    "\t",
    "\x7f",
    # known makers next to other text
    "Intel Corporation - John's lab",
    "MediaTek, Inc. (Robin)",
    "Realtek's Robin",
    "intelrobin",
    "Robin AMD 192.0.2.1",
    "NVIDIA_robin",
    "Samsung Galaxy of Robin",
    # generic values
    "Microsoft",
    "(Standard system devices)",
    "Generic",
    "",
    "   ",
    # other scripts
    "Ｉｎｔｅｌ",
    "Ïntel",
    "日本語のデバイス",
)
SEPARATORS = (" ", "", ", ", "-", "_", "\n", "'s ", ": ", "/")
NOT_TEXT = (None, 5, 3.5, True, ["Robin"], {"name": "Robin"})
REAL_CLASSES = (
    "Bluetooth",
    "Net",
    "MEDIA",
    "USB",
    "Display",
    "HIDClass",
    "WPD",
    "Printer",
    "Unknown",
)
REAL_BUSES = ("USB", "PCI", "BTHENUM", "BTHLE", "SWD", "HID", "ROOT")
CASES = 3000


def _hostile_text(rng: random.Random) -> object:
    roll = rng.random()
    if roll < 0.05:
        return rng.choice(NOT_TEXT)
    if roll < 0.08:
        return rng.choice(PIECES) * rng.randint(200, 10_000)
    if roll < 0.12:
        return "".join(chr(rng.randint(0, 0x2FFF)) for _ in range(40))
    count = rng.randint(1, 4)
    parts = [rng.choice(PIECES) for _ in range(count)]
    text = parts[0]
    for part in parts[1:]:
        text += rng.choice(SEPARATORS) + part
    return text


def _pick(rng: random.Random, real: tuple) -> object:
    return rng.choice(real) if rng.random() < 0.5 else _hostile_text(rng)


def hostile_records(seed: int = 8, cases: int = CASES) -> list[list[dict]]:
    """Lists of one or two records whose free text is hostile."""
    rng = random.Random(seed)
    made = []
    for _ in range(cases):
        record = {
            "class": _pick(rng, REAL_CLASSES),
            "name": _hostile_text(rng),
            "manufacturer": _hostile_text(rng),
            "status": _pick(rng, ("Error", "Unknown", "Degraded")),
            "problem": rng.choice(PROBLEMS + ODD_PROBLEMS),
            "code": rng.choice(CODES + ODD_CODES),
            "bus": _pick(rng, REAL_BUSES),
        }
        made.append([record] * rng.choice(COUNTS))
    return made


def _findings(records: list) -> set[tuple]:
    result = devices.evaluate(devicekind.generalize(ok(records)))
    return {
        (item.title, item.found, item.means, item.do)
        for item in result.findings
    }


@functools.cache
def reachable_findings() -> frozenset[tuple]:
    """Every finding the tables can produce, from clean inputs."""
    classes = [*sorted(devicekind.CLASS_KINDS), "Bluetooth", None]
    makers = [*devicemaker.MAKER_NAMES, None]
    found: set[tuple] = set()
    for cls, bus, maker, problem in itertools.product(
        classes, CLEAN_BUSES, makers, PROBLEMS
    ):
        record = {
            **device(None, cls, "Error", problem, bus),
            "manufacturer": maker,
        }
        for count in COUNTS:
            found |= _findings([record] * count)
    for cls, bus, maker, code in itertools.product(
        classes, CLEAN_BUSES, makers, CODES
    ):
        record = {
            **device(None, cls, "Error", None, bus, code),
            "manufacturer": maker,
        }
        for count in COUNTS:
            found |= _findings([record] * count)
    return frozenset(found)


def test_hostile_records_only_ever_give_findings_the_tables_can_make():
    reachable = reachable_findings()
    strays = []
    for records in hostile_records():
        for finding in _findings(records):
            if finding not in reachable:
                strays.append((records[0], finding))
    assert not strays, strays[:3]


def test_raw_hostile_records_also_give_only_table_made_text_when_hidden():
    # Review round 4 (U4): even without ``generalize`` first, the text a
    # view shows with hiding on is one the tables can make.
    reachable = reachable_findings()
    strays = []
    for records in hostile_records(seed=10, cases=1000):
        result = devices.evaluate(ok(records)).shown(hidden=True)
        for item in result.findings:
            finding = (item.title, item.found, item.means, item.do)
            if finding not in reachable:
                strays.append((records[0], finding))
    assert not strays, strays[:3]


def test_every_device_text_is_a_member_of_the_finite_set():
    every = devicetext.every_text()
    for records in hostile_records(seed=80, cases=500):
        record = records[0]
        (safe,) = devicekind.generalize(ok([record])).records
        assert devicetext.label(safe.kind, safe.maker) in every
        assert devicetext.label(safe.kind, safe.maker, 2) in every


def test_the_finite_set_is_built_from_table_words_only():
    words = set()
    for kind in devicekind.ALL_KINDS:
        words |= set(kind.one.split()) | set(kind.many.split())
    for maker in devicemaker.MAKER_NAMES:
        words |= set(maker.split())
    words |= {"unidentified", "device", "devices", "2"}
    for text in devicetext.every_text():
        for word in text.split():
            assert word in words or word.isdecimal(), text


def test_a_numeric_code_is_shown_only_as_the_fixed_sentence():
    # 22 is a device the user disabled: it is not reported at all.
    for code in (c for c in CODES[1:] if c != 22):
        record = device(None, "Net", "Error", None, "USB", code)
        (item,) = devices.evaluate(ok([record])).shown(hidden=True).findings
        expected = "Windows reports a problem" + (
            f" (problem code {code})" if code else ""
        )
        assert item.found.startswith(expected + " with ")


def test_a_code_that_is_not_a_documented_number_is_never_shown():
    for code in ODD_CODES:
        record = device(None, "Net", "Error", None, "USB", code)
        (item,) = devices.evaluate(ok([record])).shown(hidden=True).findings
        assert "problem code" not in item.found
        assert str(code) not in item.found


def test_named_secrets_never_reach_the_stream_safe_finding():
    record = {
        **device("Robin's Headphones 192.0.2.44", "Bluetooth", "Error", 31),
        "manufacturer": "MediaTek, Inc. - Robin's lab S/N Q7M4X9",
        "bus": "USB",
    }
    (item,) = devices.evaluate(devicekind.generalize(ok([record]))).findings
    texts = " ".join([item.title, item.found, item.means, *item.do])
    for secret in ("Robin", "192.0", "Q7M4X9", "lab", "Inc"):
        assert secret not in texts
    assert item.title == "A MediaTek Bluetooth adapter has a driver problem"
