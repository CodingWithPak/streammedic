"""The owner's real service and crash records of 2026-12-03, as fixtures.

Read from the owner's System and Application logs (30 days) on
2026-12-03. The names are those Windows and widely used products ship
with; the properties are the raw strings Windows gives (for event 7023
the second property is the Windows error as an insertion string such as
``%%50``). Each record is laid out as the collectors return it, so the
fixtures run through the same rules as a real scan. Times are written in
UTC; only their order and their age at ``TAKEN`` matter.
"""

from __future__ import annotations

from builders import CAP, app_fields, digest
from identities import win

# When the owner's scan was taken.
TAKEN = "2026-12-03T15:00:00+00:00"

MAPS = "Downloaded Maps Manager"
AUDIO = "Windows Audio"
ORCHESTRATOR = "Update Orchestrator Service"
STEAM = "Steam Client Service"
EPIC = "Epic Online Services"
INSIGHTS = "Microsoft Usage and Quality Insights"
DISCOVERY = "Function Discovery Resource Publication"
CLEANMGR = "cleanmgr.exe"


def service_record(when: str, event_id: int, props: list[str]) -> dict:
    """One service record as the services collector returns it."""
    whole = [p.strip(" \t") for p in props]
    return {
        "time": f"2026-{when}:00.0000000+00:00",
        "id": event_id,
        "props": [p[:CAP] for p in whole],
        "lens": [len(p) for p in whole],
        "ids": [digest(p) for p in whole],
    }


def _many(event_id, name, detail, moments):
    return [service_record(m, event_id, [name, detail]) for m in moments]


MAPS_RECORDS = _many(
    7023,
    MAPS,
    "%%50",
    (
        "12-03T07:42",
        "12-02T15:20",
        "11-27T12:22",
        "11-23T14:03",
        "11-23T12:50",
        "11-22T17:59",
        "11-14T12:40",
        "11-11T20:52",
        "11-11T19:20",
        "11-11T17:49",
        "11-11T04:34",
    ),
)
ORCHESTRATOR_RECORDS = _many(
    7023,
    ORCHESTRATOR,
    "%%2149884192",
    ("12-03T07:53", "12-03T07:42", "11-23T12:47"),
)
AUDIO_RECORDS = [
    service_record(when, 7031, [AUDIO, count])
    for when, count in (
        ("11-23T13:02", "1"),
        ("11-23T12:35", "1"),
        ("11-19T18:08", "3"),
        ("11-19T12:34", "2"),
        ("11-18T23:49", "1"),
        ("11-17T13:24", "2"),
        ("11-16T17:06", "1"),
        ("11-11T17:53", "1"),
        ("11-09T19:51", "1"),
    )
]
EPIC_RECORDS = _many(7024, EPIC, "%%75", ("11-27T18:40", "11-16T17:04"))
INSIGHTS_RECORDS = _many(
    7023, INSIGHTS, "%%2147943515", ("11-11T20:12", "11-11T19:13")
)
DISCOVERY_RECORDS = _many(7023, DISCOVERY, "%%2147942487", ("11-23T14:01",))
STEAM_RECORDS = [
    record
    for when in ("11-16T12:14", "11-12T14:12")
    for record in (
        service_record(when, 7009, ["30000", STEAM]),
        service_record(when, 7000, [STEAM, "%%1053"]),
    )
]

SERVICE_RECORDS = (
    MAPS_RECORDS
    + ORCHESTRATOR_RECORDS
    + AUDIO_RECORDS
    + EPIC_RECORDS
    + INSIGHTS_RECORDS
    + DISCOVERY_RECORDS
    + STEAM_RECORDS
)

# A clean Windows Sandbox (Windows 11 24H2, build 26100.10075), read on
# 2026-12-03: the service names as the coordinator's reading gave them.
LUAFV = "luafv"
SANDBOX_RECORDS = (
    _many(7000, LUAFV, "%%1275", ("12-03T09:01", "12-03T09:02", "12-03T09:03"))
    + _many(7000, "edgeupdate", "%%2", ("12-03T09:01",))
    + _many(7023, "netprofm", "%%21", ("12-03T09:02",))
    + _many(7023, MAPS, "%%50", ("12-03T09:03",))
)

_CLEANMGR_DAYS = (
    "12-03T14:30",
    "12-02T18:31",
    "12-01T19:07",
    "11-30T19:21",
    "11-29T23:23",
    "11-28T01:21",
    "11-26T16:02",
    "11-25T14:28",
    "11-24T15:15",
    "11-23T14:37",
    "11-22T18:41",
    "11-20T14:52",
    "11-19T14:39",
    "11-18T15:03",
)


def cleanmgr_crash(when: str) -> dict:
    """One Application Error record for Disk Cleanup in System32.

    The collector reports the folder only as ``system`` (true: the
    folder is Windows' own); the path itself never leaves PowerShell.
    """
    path = win("C:", "WINDOWS", "system32", CLEANMGR)
    return {
        "time": f"2026-{when}:00.0000000+00:00",
        "log": "Application",
        "id": 1000,
        "provider": "Application Error",
        "system": True,
        **app_fields(path),
    }


CRASH_RECORDS = [cleanmgr_crash(when) for when in _CLEANMGR_DAYS]
