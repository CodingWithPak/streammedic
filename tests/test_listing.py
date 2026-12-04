"""One order for both views, and which rows stay open (ticket 34).

``listing.ordered`` decides the order of the checks and of the findings
inside them; ``listing.holds`` decides which rows stay open across a
redraw. Both are pure. The window's list (offscreen) and text mode must
list the same findings, with the same severity words, in the same
order.
"""

from __future__ import annotations

import windowhelpers as h
from PySide6.QtWidgets import QLabel

from streammedic import listing, textview
from streammedic.model import Report, Severity
from streammedic.rules import crashes, devices, disk_memory, services
from streammedic.window.findings import CheckList


def every_severity() -> Report:
    """Findings of every severity spread over all four checks.

    The checks are given in scan order (crashes, services, devices,
    disk), which is not the order they are listed in.
    """
    bad, warn, ok = Severity.BAD, Severity.WARN, Severity.OK
    return Report(
        (
            h.result(
                crashes.NAME,
                h.finding("Example game stopped", warn),
                h.finding("Example tool noted", ok),
            ),
            h.result(services.NAME, h.finding("Example service noted", ok)),
            h.result(
                devices.NAME,
                h.finding("Example camera noted", ok),
                h.finding("Example adapter failed", bad),
                h.finding("Example mouse paused", warn),
            ),
            h.result(
                disk_memory.NAME,
                h.finding("Example disk failing", bad),
                h.finding("Example drive noted", ok),
            ),
        ),
        hidden=True,
    )


def text_listing(report: Report) -> list[tuple[str, str, str]]:
    """(check, severity word, title) of each finding text mode prints."""
    listed, check = [], None
    for line in textview.render_report(report).splitlines()[1:]:
        if line and not line.startswith(" "):
            check = line.partition(":")[0]
        elif line.startswith("  [") and "] " in line:
            word, title = line[3:].split("] ", 1)
            listed.append((check, word, title))
    return listed


def window_listing(report: Report) -> list[tuple[str, str, str]]:
    """(check, severity word, title) of each row the window's list shows."""
    checks = CheckList()
    try:
        checks.fill(report, set())
        listed = []
        for band in checks.bands:
            for row in band.rows:
                (word,) = [
                    label.text()
                    for label in row.header.findChildren(QLabel)
                    if label.objectName() == "severity"
                ]
                listed.append((band.result_name, word, row.finding.title))
        return listed
    finally:
        checks.clear()
        checks.deleteLater()


def test_the_report_holds_every_severity_in_every_check():
    report = every_severity()
    assert len(report.results) == 4
    assert {item.severity for item in report.findings} == set(Severity)


def test_the_window_and_text_mode_list_the_same_findings_in_order(qapp):
    report = every_severity()
    in_window = window_listing(report)
    assert in_window == text_listing(report)
    assert [check for check, _, _ in in_window] == [
        devices.NAME,
        devices.NAME,
        devices.NAME,
        disk_memory.NAME,
        disk_memory.NAME,
        crashes.NAME,
        crashes.NAME,
        services.NAME,
    ]
    assert [word for _, word, _ in in_window[:3]] == [
        "Problem",
        "Warning",
        "OK",
    ]


def test_ordered_puts_the_worst_shown_news_first_and_keeps_ties():
    shown = every_severity().shown().results
    names = [result.name for result in listing.ordered(shown)]
    assert names == [
        devices.NAME,
        disk_memory.NAME,
        crashes.NAME,
        services.NAME,
    ]
    by_name = {result.name: result for result in shown}
    for result in listing.ordered(shown):
        assert result is by_name[result.name]


def test_a_check_that_could_not_run_sits_above_the_quiet_ones():
    report = Report(
        (
            h.result(h.NAMES[0]),
            h.result(h.NAMES[1], reason="Refused"),
            h.result(h.NAMES[2], h.finding("Example part", Severity.WARN)),
        )
    )
    names = [r.name for r in listing.ordered(report.shown().results)]
    assert names == [h.NAMES[2], h.NAMES[1], h.NAMES[0]]


def test_holds_matches_the_same_key_and_the_group_that_holds_it():
    opened = {("Devices", (1,)), ("Crashes", (0, 2))}
    assert listing.holds(opened, "Devices", (1,))
    assert listing.holds(opened, "Crashes", (0,))
    assert listing.holds(opened, "Crashes", (0, 2))
    assert not listing.holds(opened, "Crashes", (0, 1))
    assert not listing.holds(opened, "Services", (1,))
    assert not listing.holds(opened, "Devices", ())
    assert not listing.holds(set(), "Devices", (1,))
