"""With hiding on, the report holds only the tool's own words (ticket 11).

The proof is by pairing. Each generated case has hostile free text
(account names, addresses, serials, paths, markup, control characters,
look-alike letters, very long text, list entries next to other text, a
list entry repeated). Its mirror is the same case with every piece of
free text that is not exactly a list entry replaced by an invented,
clean unknown name. The expectation is built by the test from how it
made the case, not by the code under test.

* The hidden report of a hostile case equals the hidden report of its
  mirror: a hostile name can change nothing a viewer sees, so every
  text is one the code makes from clean inputs (the closed set).
* The mirror's hidden report never holds the invented unknown names.
* Shuffling the source records leaves the hidden report the same.
"""

from __future__ import annotations

import random

import test_scan
from builders import app_crash, app_hang, crash_event, device, disk, ok
from builders import service_failure
from builders import stamp, volume

from streammedic import devicemaker, programkind, scan, servicenames
from streammedic.model import ShownReport
from streammedic.rules import crashes, devices, disk_memory, services

BACK = chr(92)
CASES = 400
# Marks the invented unknown names of a mirror; never shown.
MARK = "Zq"

PIECES = (
    "Robin",
    "robin.smith@example.com",
    BACK.join(["EXAMPLE", "robin"]),
    "O'Brien",
    "Robin's Headphones",
    "192.0.2.44",
    "2001:db8::1",
    "00:1A:2B:3C:4D:5E",
    "S/N: Q7M4X9",
    "4C4C4544-0042-3510-8051-B4C04F4A4E32",
    "PROFIL~1",
    BACK.join(["D:", "Profile Trees", "Avery Quill", "notes.txt"]),
    "Robin@westmere.example",
    "<b>bold</b>",
    "<img src=x onerror=alert(1)>",
    "&amp;",
    "\x1b[2J",
    "\r\n",
    "\x00",
    "‮",
    "​",
    "\t",
    "Wіndows Audio",
    "Ｓteam Client Service",
    "Steam Steam Steam",
    "Windows Audio Windows Audio",
    "Windows Audio (Robin)",
    "svchost.exe.robin",
    "Intel Corporation - John's lab",
    "Samsung SSD of Robin",
    "日本語",
)
SEPARATORS = (" ", "", ", ", "-", "_", "'s ", ": ")
LISTED_SERVICES = (
    "Windows Audio",
    "Steam Client Service",
    "Downloaded Maps Manager",
    "Function Discovery Resource Publication",
    "Print Spooler",
    "Update Orchestrator Service",
)
LISTED_PROGRAMS = (
    "svchost.exe",
    "python.exe",
    "ffmpeg.exe",
    "chrome.exe",
    "cleanmgr.exe",
)
# The second property of a 7023 or 7024 record: the error as Windows
# writes it. The forms of code 50 that the exemption table accepts stay
# as they are in the mirror; any other text becomes an invented one.
EXEMPT_FORMS = ("%%50", "%%2147942450")
DETAILS = EXEMPT_FORMS + ("50", "%%5", "%%50x", "", "%%1115")


def hostile_text(rng: random.Random) -> str:
    if rng.random() < 0.05:
        return rng.choice(PIECES) * rng.randint(20, 400)
    parts = [rng.choice(PIECES) for _ in range(rng.randint(1, 3))]
    text = parts[0]
    for part in parts[1:]:
        text += rng.choice(SEPARATORS) + part
    return text


def listed_spelling(rng: random.Random, entry: str) -> str:
    """A list entry in another case, with outer spaces."""
    text = "".join(
        char.upper() if rng.random() < 0.5 else char.lower() for char in entry
    )
    return rng.choice(("", " ", "  ")) + text + rng.choice(("", " "))


def _names(rng, listed, unknown_of):
    """(hostile, mirror) name pairs: a list entry, or an unknown."""
    pairs = []
    for index in range(rng.randint(1, 11)):
        if rng.random() < 0.35:
            entry = rng.choice(listed)
            pairs.append((listed_spelling(rng, entry), entry))
        else:
            pairs.append(unknown_of(index, hostile_text(rng)))
    # The same list entry twice is one name; keep the first of each.
    seen, kept = set(), []
    for hostile, mirror in pairs:
        if mirror.lower() not in seen:
            seen.add(mirror.lower())
            kept.append((hostile, mirror))
    return kept


def _unknown_service(index, text):
    return f"u{index}-{text}", f"{MARK} Service {index}"


def _unknown_program(index, text):
    plain = text.replace(BACK, "").replace("/", "")
    return f"u{index}-{plain}", f"{MARK.lower()}{index}.exe"


def service_case(rng):
    """Services with records of mixed kinds, of one kind each, or only of
    errors reported (so merged findings of error reports appear), at
    counts on both sides of the Warning and Problem levels."""
    hostile, mirror = [], []
    mode = rng.choice(("mixed", "one kind", "errors only"))
    for name, clean in _names(rng, LISTED_SERVICES, _unknown_service):
        if mode == "mixed":
            events = SERVICE_EVENTS
        elif mode == "one kind":
            events = rng.choice(SERVICE_KINDS)
        else:
            events = ERROR_EVENTS
        for _ in range(rng.choice((1, 2, 3, 4, 7, 8, 9))):
            day, event = rng.randint(1, 19), rng.choice(events)
            detail = clean_detail = None
            if event in (7023, 7024):
                detail = rng.choice(DETAILS + (hostile_text(rng),))
                exempt_form = detail in EXEMPT_FORMS
                clean_detail = detail if exempt_form else f"{MARK} code"
            hostile.append(service_failure(name, day, 10, event, detail))
            mirror.append(service_failure(clean, day, 10, event, clean_detail))
    return {"services": hostile}, {"services": mirror}


SERVICE_EVENTS = (7031, 7034, 7009, 7000, 7023, 7024)
# The events of each kind of stop, as the test writes them (crashed,
# did not start, reported an error and stopped).
ERROR_EVENTS = (7023, 7024)
SERVICE_KINDS = ((7031, 7034), (7000,), (7009,), ERROR_EVENTS)


def crash_case(rng):
    hostile, mirror = [], []
    places = ({"system": True}, {"system": False}, {})
    # Whether the collector found the program in Windows' own folders:
    # any of the three, unless the case fixes it.
    pairs = [
        (name, clean, rng.choice(places))
        for name, clean in _names(rng, LISTED_PROGRAMS, _unknown_program)
    ]
    if rng.random() < 0.3:
        path = BACK.join(["D:", "Demo", "svchost.exe"])
        pairs.append((path, path, rng.choice(places)))
    if rng.random() < 0.3:
        # A listed application that ran from a Windows folder (review R3-6).
        path = BACK.join(["C:", "Windows", "System32", "chrome.exe"])
        pairs.append((path, path, {"system": True}))
    for name, clean, place in pairs:
        # Crashes only, freezes only, or both, so each title is reached.
        makers = rng.choice(((app_crash,), (app_hang,), (app_crash, app_hang)))
        for _ in range(rng.choice((1, 5, 6))):
            day = rng.randint(1, 19)
            make = rng.choice(makers)
            hostile.append({**make(name, day), **place})
            mirror.append({**make(clean, day), **place})
    return {"crashes": hostile}, {"crashes": mirror}


def device_case(rng):
    hostile, mirror = [], []
    for index in range(rng.randint(1, 4)):
        cls = rng.choice(("Bluetooth", "Net", "MEDIA", "USB", "Unknown"))
        problem = rng.choice((10, 28, 31, 43, None))
        maker = rng.choice((hostile_text(rng), "Intel Corporation", None))
        # The mirror's maker is the listed maker the hostile text gives,
        # or a different, invented unknown one: never the same text.
        listed = devicemaker.maker_of(maker) if maker else None
        clean_maker = listed or (f"{MARK} Maker {index}" if maker else None)
        bus = rng.choice(("USB", "BTHENUM", "PCI"))
        code = rng.choice((10, 28, 31, 43, 58, None))
        record = device("", cls, "Error", problem, bus, code)
        hostile.append(
            {**record, "manufacturer": maker, "name": hostile_text(rng)}
        )
        mirror.append(
            {
                **record,
                "manufacturer": clean_maker,
                "name": f"{MARK} Device {index}",
            }
        )
    return {"devices": hostile}, {"devices": mirror}


def _mirror_letter(letter: str) -> str:
    if len(letter) == 1 and letter.isascii() and letter.isalpha():
        return letter
    cleaned = " ".join(letter.split())
    if len(cleaned) == 1 and cleaned.isalpha():
        return "é"
    return "%%"


KNOWN_HEALTH = ("Warning", "Unhealthy", "Healthy")
UNKNOWN_HEALTH = ("Robin", "Robin's Headphones", "S/N: Q7M4X9", "Wіndows")


def disk_case(rng):
    hostile, mirror = [], []
    for index in range(rng.randint(1, 4)):
        name = hostile_text(rng)
        health = rng.choice(KNOWN_HEALTH + UNKNOWN_HEALTH)
        # An unknown health text gets a different unknown text in the
        # mirror, so a hidden report that copied it could not match.
        clean_health = (
            health if health in KNOWN_HEALTH else f"{MARK} Health {index}"
        )
        maker = devicemaker.maker_of(name) or ""
        hostile.append(disk(name, health))
        mirror.append(disk(f"{maker} {MARK} Disk {index}", clean_health))
        letter = rng.choice(
            ("C", "d", " E", "Ｃ", "CD", "1", hostile_text(rng))
        )
        # A size of zero is a drive whose free space could not be read.
        size = rng.choice((1000 * 1024**3, 512 * 1024**3, 0))
        # One byte under each free-space edge reaches "just under".
        under_edges = tuple(
            size * edge // 100 - 1
            for edge in (
                disk_memory.FREE_BAD_PERCENT,
                disk_memory.FREE_WARN_PERCENT,
            )
        )
        free = rng.choice(
            (10 * 1024**3, 40 * 1024**3, 300 * 1024**3) + under_edges
        )
        free = free if size else 0
        hostile.append(volume(letter, size, free))
        mirror.append(volume(_mirror_letter(letter), size, free))
    return {"disk": hostile}, {"disk": mirror}


# One record maker per check, by the check's name. Every check in
# ``scan.CHECKS`` needs one here, or the hiding proof does not cover it.
MAKERS = {
    crashes.NAME: crash_case,
    services.NAME: service_case,
    devices.NAME: device_case,
    disk_memory.NAME: disk_case,
}


def hidden(records: dict) -> ShownReport:
    checks = test_scan.fake_checks(**{k: ok(v) for k, v in records.items()})
    finished = scan.Scan(checks, scan.collect_all(checks))
    return scan.report_of(finished, hidden=True).shown()


def texts(report) -> list[str]:
    found = []
    for result in report.results:
        found += [result.reason, result.ok_line, *result.notes]
        for item in result.findings:
            found += [item.title, item.found, item.means, *item.do]
    return found


def cases(seed: int, count: int = CASES):
    rng = random.Random(seed)
    makers = [MAKERS[c.name] for c in scan.CHECKS if c.name in MAKERS]
    return [makers[index % len(makers)](rng) for index in range(count)]


def test_the_hiding_proof_covers_every_check():
    missing = [c.name for c in scan.CHECKS if c.name not in MAKERS]
    assert not missing, (
        f"The check {missing[0]!r} in scan.CHECKS has no record maker in "
        "tests/test_hidden_closed.py. Add a maker for it to MAKERS, so the "
        "hiding proof covers it."
    )


def test_hostile_text_never_changes_the_hidden_report():
    strays = []
    for bad, clean in cases(11):
        if hidden(bad) != hidden(clean):
            strays.append(bad)
    assert not strays, strays[:2]


def test_the_mirrors_never_show_an_unknown_name():
    for _bad, clean in cases(12, 200):
        for text in texts(hidden(clean)):
            assert MARK not in text and MARK.lower() not in text, text


def test_the_hidden_report_is_a_safe_report_with_no_full_text():
    for bad, _clean in cases(13, 40):
        report = hidden(bad)
        assert type(report) is ShownReport and report.hidden
        for result in report.results:
            assert all(not item.named for item in result.findings)


def test_shuffling_the_source_records_leaves_the_hidden_report_the_same():
    rng = random.Random(14)
    for bad, _clean in cases(15, 200):
        ((key, records),) = bad.items()
        shuffled = list(records)
        rng.shuffle(shuffled)
        assert hidden({key: shuffled}) == hidden(bad)


def test_one_unknown_name_for_another_leaves_the_hidden_report_the_same():
    when = stamp(19)
    for key, make in (
        ("services", lambda n: [{**service_failure(n), "time": when}] * 9),
        ("crashes", lambda n: [app_crash(f"{n}.exe")] * 6),
        ("devices", lambda n: [device(n, "Bluetooth", "Error", 43, "USB")]),
        ("disk", lambda n: [disk(n, "Warning")]),
    ):
        first = hidden({key: make("Robin Field Laptop")})
        for other in ("Garage Box 7", "x", "Robin" * 50, "S/N Q7M4X9"):
            assert hidden({key: make(other)}) == first, (key, other)


def test_the_lists_hold_the_names_this_pc_needs():
    for name in LISTED_SERVICES:
        assert servicenames.known_service(name) == name
    for name in LISTED_PROGRAMS:
        assert programkind.known_program(name) == name
    assert len(servicenames.KNOWN_SERVICES) >= 200


def test_the_shutdown_sentence_is_the_same_whatever_the_event_text():
    def shutdown(message):
        return {**crash_event(41, day=12), "message": message}

    plain = hidden({"crashes": [shutdown("")]})
    for message in PIECES:
        assert hidden({"crashes": [shutdown(message)]}) == plain
    (item,) = plain.results[0].findings
    assert item.found.endswith("most recently recorded on Nov 12, 2026.")
