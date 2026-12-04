"""Hand-written records with invented names, for the rule tests.

Each record is shaped as the collector's command returns it: a name
with its outer spaces trimmed, cut to the cap, with its full length and
the SHA-256 digest of the whole trimmed name (A to Z folded) beside it.
"""

import hashlib
import re

from streammedic.model import CheckResult
from streammedic.powershell import PsResult
from streammedic.textlimit import MAX_TEXT_CHARS


def ok(records):
    return PsResult(ok=True, records=records)


def stamp(day, hour=10, minute=0):
    return f"2026-11-{day:02d}T{hour:02d}:{minute:02d}:00.0000000+00:00"


BLUE_SCREEN_PROVIDER = "Microsoft-Windows-WER-SystemErrorReporting"
# The sources Windows itself uses for each event number.
PROVIDER_OF = {
    41: "Microsoft-Windows-Kernel-Power",
    6008: "EventLog",
    1000: "Application Error",
    1002: "Application Hang",
}


def crash_event(event_id, day=10, hour=10, minute=0, message="", log=None):
    if log is None:
        log = "Application" if event_id in (1000, 1002) else "System"
    return {
        "time": stamp(day, hour, minute),
        "log": log,
        "id": event_id,
        "provider": PROVIDER_OF.get(event_id, "Example Provider"),
        "message": message,
    }


CAP = MAX_TEXT_CHARS


def digest(text):
    """The digest the commands make of a whole, trimmed name.

    Only the letters A to Z are put in lower case first.
    """
    folded = "".join(c.lower() if "A" <= c <= "Z" else c for c in text)
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()


def app_fields(path):
    """``app``, ``app_len`` and ``app_id`` as the crashes command makes them.

    The path is trimmed of ASCII spaces and tabs and A to Z is put in
    lower case; every field comes from the file name after the last
    slash of that one value.
    """
    value = "".join(
        c.lower() if "A" <= c <= "Z" else c for c in path.strip(" \t")
    )
    name = re.split(r"[\\/]", value)[-1]
    return {"app": name[:CAP], "app_len": len(name), "app_id": digest(name)}


def app_crash(name="example.exe", day=10, hour=10):
    """Event 1000, from the program's path ``name``."""
    return {**crash_event(1000, day, hour), **app_fields(name)}


def blue_screen(day=10, hour=10, minute=0, provider=None):
    return {
        **crash_event(1001, day, hour, minute, log="System"),
        "provider": provider or BLUE_SCREEN_PROVIDER,
        "message": "The computer has rebooted from a bugcheck.",
    }


def app_hang(name="example.exe", day=10, hour=10):
    """Event 1002, from the program's path ``name``."""
    return {**crash_event(1002, day, hour), **app_fields(name)}


# What Windows puts in the first two properties of each service event.
# Only 7009 starts with the timeout; the others start with the name.
SERVICE_PROPS = {
    7000: lambda name: [name, "The service did not respond in time."],
    7009: lambda name: ["30000", name],
    7023: lambda name: [name, "The parameter is incorrect."],
    7024: lambda name: [name, "%%-2147023838"],
    7031: lambda name: [name, "2"],
    7034: lambda name: [name, "3"],
}


def service_failure(
    name="Example Service", day=10, hour=10, event_id=7031, detail=None
):
    """A service record; ``detail`` replaces the second property (the
    Windows error for 7023, the service's own code for 7024)."""
    props = SERVICE_PROPS[event_id](name)
    if detail is not None:
        assert props[0] == name, "detail is the second property"
        props = [name, detail]
    whole = [p.strip(" 	") for p in props]
    return {
        "time": stamp(day, hour),
        "id": event_id,
        "props": [p[:CAP] for p in whole],
        "lens": [len(p) for p in whole],
        "ids": [digest(p) for p in whole],
        "message": f"The {name} service terminated unexpectedly.",
    }


def device(
    name="Example Adapter",
    cls="Net",
    status="Error",
    problem=None,
    bus=None,
    code=None,
):
    return {
        "class": cls,
        "name": name,
        "status": status,
        "problem": problem,
        "bus": bus,
        "code": code,
    }


def disk(name="Example Disk", health="Healthy"):
    return {
        "kind": "disk",
        "name": name,
        "health": health,
        "operational": "OK",
    }


def volume(letter="C", size=1000, free=500):
    return {"kind": "volume", "letter": letter, "size": size, "free": free}


def memory(total_kb=1000, free_kb=500):
    return {"kind": "memory", "total_kb": total_kb, "free_kb": free_kb}


def low_memory(day=10):
    return {
        "kind": "lowmemory",
        "time": stamp(day),
        "id": 2004,
        "message": "Windows ran low on memory.",
    }


def all_texts(result: CheckResult):
    """Every sentence a user would read in one check result.

    That is with hiding on and with it off: a finding's own text and the
    text of the findings that name what it stands for.
    """
    texts = [result.ok_line, result.reason, *result.notes]
    for finding in result.findings:
        for item in (finding, *finding.named):
            texts += [item.title, item.found, item.means, *item.do]
    return [t for t in texts if t]
