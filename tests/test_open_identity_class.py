"""Switching hiding keeps open the row about the same finding, for any mix.

Review round 14 (R14-1): a finding with exactly one named counterpart
closed when names were revealed, because its identity changed. This is
the class check: for varied record mixes it opens every row of each
view, switches, and compares the rows that open with what the rows are
about, worked out here from their text and not from the identity.
"""

from __future__ import annotations

import dataclasses

import builders as b
import pytest

from streammedic.model import Report
from streammedic.rules import crashes, devices, disk_memory, services
from streammedic.window.findings import CheckList


def crashes_of(*names, blue=False):
    records = [b.blue_screen(day=3)] if blue else []
    for place, name in enumerate(names):
        records += [b.app_crash(name, day=12, hour=place) for _ in range(5)]
    return records


def failures_of(name, count, day):
    return [
        b.service_failure(name, day=day, hour=hour) for hour in range(count)
    ]


def mix(crash=(), service=(), device=(), disk=()):
    return Report(
        (
            crashes.evaluate(b.ok(list(crash))),
            services.evaluate(b.ok(list(service))),
            devices.evaluate(b.ok(list(device))),
            disk_memory.evaluate(b.ok(list(disk))),
        )
    )


MIXES = {
    "one known program": mix(crash=crashes_of("chrome.exe")),
    "one unlisted program": mix(crash=crashes_of("garagebox.exe")),
    "two unlisted programs": mix(
        crash=crashes_of("garagebox.exe", "gizmotron.exe")
    ),
    "one device": mix(device=[b.device("Example Adapter")]),
    "two devices of one kind": mix(
        device=[b.device("Example Adapter"), b.device("Other Adapter")]
    ),
    "services merged into one": mix(
        service=failures_of("Garage Box Sync", 3, 4)
        + failures_of("Garage Box Backup", 4, 5)
    ),
    "one disk and a full drive": mix(
        disk=[
            b.disk("Example Disk", "Warning"),
            b.volume("D", 1000, 10),
            b.memory(1000, 500),
        ]
    ),
    "every check, several groups in each": mix(
        crash=crashes_of("chrome.exe", "garagebox.exe", "gizmotron.exe")
        + crashes_of(blue=True),
        service=failures_of("Print Spooler", 8, 3)
        + failures_of("Garage Box Sync", 8, 4)
        + failures_of("Garage Box Backup", 8, 5)
        + failures_of("Gizmo Helper", 3, 6)
        + failures_of("Gizmo Updater", 3, 7),
        device=[
            b.device("Example Adapter"),
            b.device("Other Adapter"),
            b.device("Example Camera", cls="Camera"),
            b.device("Other Camera", cls="Camera"),
            b.device("Example Mouse", cls="Mouse"),
        ],
        disk=[
            b.disk("Example Disk", "Warning"),
            b.disk("Other Disk", "Warning"),
            b.disk("Spare Disk", "Unhealthy"),
            b.volume("D", 1000, 10),
            b.memory(1000, 10),
        ],
    ),
}


def _plain(item):
    return dataclasses.replace(item, named=())


def _choices(raw, row, hidden):
    """Every set of underlying findings the row's text could be about.

    An underlying finding is (check, place of the raw finding, place
    among its named ones, or None when it has none).
    """
    check = raw.name
    choices = []
    for place, item in enumerate(raw.findings):
        parts = [(check, place, n) for n in range(len(item.named))]
        if hidden or not item.named:
            if _plain(item) == row.finding:
                choices.append(frozenset(parts or [(check, place, None)]))
            continue
        choices += [
            frozenset([part])
            for part, other in zip(parts, item.named)
            if _plain(other) == row.finding
        ]
    return choices


def about(report, checks, hidden):
    """What each row of the filled list is about, in row order."""
    raw = {result.name: result for result in report.results}
    found = []
    for band in checks.bands:
        for row in band.rows:
            choices = _choices(raw[band.result_name], row, hidden)
            assert len(choices) == 1, row.finding.title
            found.append(choices[0])
    return found


def _title(checks, place):
    return checks.rows()[place].finding.title


def _cases(report, qapp):
    """Open each row of each view, switch, and say every wrong result."""
    checks = CheckList()
    wrong = []
    for hidden in (True, False):
        view = dataclasses.replace(report, hidden=hidden)
        switched = dataclasses.replace(report, hidden=not hidden)
        checks.fill(view, set())
        count = len(checks.rows())
        for place in range(count):
            checks.fill(view, set())
            opened_about = about(report, checks, hidden)[place]
            opened_title = _title(checks, place)
            checks.rows()[place].set_open(True)
            checks.fill(switched, checks.open_keys())
            after = about(report, checks, not hidden)
            rows = checks.rows()
            expected = [i for i, it in enumerate(after) if opened_about <= it]
            actual = [i for i, row in enumerate(rows) if row.is_open()]
            if actual != expected:
                wrong.append(
                    f"opened {opened_title!r} with hiding "
                    f"{'on' if hidden else 'off'}: expected open "
                    f"{[_title(checks, i) for i in expected]}, got "
                    f"{[_title(checks, i) for i in actual]}"
                )
    checks.clear()
    checks.deleteLater()
    return wrong


def test_the_mixes_hold_every_shape():
    shapes = set()
    for report in MIXES.values():
        for result in report.results:
            for item in result.findings:
                shapes.add(min(len(item.named), 2))
    assert shapes == {0, 1, 2}


@pytest.mark.parametrize("name", list(MIXES))
def test_switching_opens_only_the_rows_about_the_open_finding(qapp, name):
    assert _cases(MIXES[name], qapp) == []
