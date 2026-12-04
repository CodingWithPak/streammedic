"""The hiding proof reaches every service, crash and free-space family.

``test_hidden_closed`` shows that hostile record text never changes the
hidden report, but only for the sentences its random cases produce. This
test counts, over the same cases, how many hidden reports show each
sentence family of the services and crashes checks that ticket 50 added
or changed, and fails with the name of any family never reached.

The families are read from the rules' own words: every ``_MEANS_*``
sentence and every ``*_VERB`` phrase of the services rules, and the
findings the crashes rules' text functions for Windows components and
for programs that run from a Windows folder make; and the free-space
line that says a drive is just under each of the disk rules' edges
(ticket 53). A sentence added there later without a case that reaches
it fails here.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone

import test_hidden_closed as proof

from streammedic.programkind import Kind
from streammedic.rules import crashes, disk_memory, services

SEED = 11  # the seed of the proof's main test


def _norm(text: str) -> str:
    """Text with every number made one mark, so counts and dates match."""
    return re.sub(r"[0-9]+", "#", text.replace("once", "# times"))


def _service_families() -> dict[str, object]:
    families = {}
    verbs = {}
    for name in dir(services):
        value = getattr(services, name)
        if name.startswith("_MEANS") and isinstance(value, str):
            families[f"services meaning {name}"] = ("means", value)
        if name.endswith("_VERB") and isinstance(value, dict):
            for kind, verb in value.items():
                verbs[f"{name} {kind.name}"] = verb
        elif name.endswith("_VERB") and isinstance(value, str):
            verbs[name] = value
    for label, verb in verbs.items():
        if label.startswith("_FOUND_VERB"):
            families[f"services found {label}"] = ("found has", verb)
        elif label == "_MERGED_TITLE_VERB":
            families[f"services title {label}"] = ("title ends", f" {verb}")
        else:
            families[f"services title {label}"] = (
                "title ends",
                (f"keeps {verb}", f"keep {verb}"),
            )
    return families


def _crash_families() -> dict[str, object]:
    when = datetime(2026, 11, 10, 10, tzinfo=timezone.utc)
    component = crashes._AppTally(
        "x.exe", None, Kind.WINDOWS, crashes=[when] * 5
    )
    folder = crashes._AppTally(
        "x.exe", None, Kind.WINDOWS_FOLDER, crashes=[when] * 5
    )
    made = {
        "crashes named component cleanmgr.exe": crashes._component_finding(
            component, "cleanmgr.exe"
        ),
        "crashes nameless Windows-folder program": (
            crashes._folder_program_finding(folder, None)
        ),
        "crashes Windows-folder program chrome.exe": (
            crashes._folder_program_finding(folder, "chrome.exe")
        ),
        "crashes nameless Windows-folder programs": (
            crashes._unknown_folder_programs_finding([folder, folder])
        ),
    }
    families = {}
    for label, item in made.items():
        families[f"{label} title"] = ("same", "title", item.title)
        families[f"{label} found"] = ("same", "found", item.found)
        families[f"{label} meaning"] = ("same", "means", item.means)
        families[f"{label} steps"] = ("steps", item.do)
    return families


def _disk_families() -> dict[str, object]:
    return {
        f"free space just under {edge}%": (
            "disk found has",
            f" has {disk_memory.JUST_UNDER} {edge}% free ",
        )
        for edge in disk_memory.FREE_EDGES
    }


def _reached(family, items) -> bool:
    how = family[0]
    for check, item in items:
        if how == "means" and check == services.NAME:
            if item.means == family[1]:
                return True
        elif how == "found has" and check == services.NAME:
            if family[1] in item.found:
                return True
        elif how == "title ends" and check == services.NAME:
            if item.title.endswith(family[1]):
                return True
        elif how == "same" and check == crashes.NAME:
            if _norm(getattr(item, family[1])) == _norm(family[2]):
                return True
        elif how == "steps" and check == crashes.NAME:
            if item.do == family[1]:
                return True
        elif how == "disk found has" and check == disk_memory.NAME:
            if family[1] in item.found:
                return True
    return False


def families() -> dict[str, object]:
    return {
        **_service_families(),
        **_crash_families(),
        **_disk_families(),
    }


def reach_counts(seed: int = SEED) -> Counter:
    """How many of the proof's cases reach each family, hidden."""
    found = families()
    counts = Counter({label: 0 for label in found})
    for bad, _clean in proof.cases(seed):
        report = proof.hidden(bad)
        items = [(r.name, item) for r in report.results for item in r.findings]
        for label, family in found.items():
            if _reached(family, items):
                counts[label] += 1
    return counts


def test_the_families_are_read_from_the_rules():
    names = families()
    assert len([n for n in names if n.startswith("services title")]) >= 5
    assert any("_MEANS_ERROR_MANY" in n for n in names)
    assert any("nameless Windows-folder programs" in n for n in names)
    assert any("Windows-folder program chrome.exe" in n for n in names)
    assert len([n for n in names if n.startswith("free space just")]) == 2


def test_every_sentence_family_is_reached_by_the_proof():
    counts = reach_counts()
    never = sorted(label for label, count in counts.items() if count == 0)
    assert not never, f"never reached by the hiding proof: {never}"
