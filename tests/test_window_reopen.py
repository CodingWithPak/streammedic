"""Switching hiding keeps open the finding that was open, never another.

Review round 11 (R11-10): the open row used to be remembered by its
position, and hiding merges rows into groups, so a different finding
could open. Each row is now remembered by the finding it shows.
"""

from __future__ import annotations

import windowhelpers as h
from PySide6.QtWidgets import QLabel

from streammedic.model import Finding, Severity
from streammedic.window import app

CHECK = h.NAMES[1]
GROUP = "A service keeps stopping"
FIRST = "Garage Box Backup keeps stopping"
SECOND = "Garage Box Sync keeps stopping"
PLAIN_B = "Example B has a problem"
PLAIN_C = "Example C has a problem"


def named_finding(title):
    return h.finding(title)


def grouped_scan():
    group = Finding(
        severity=Severity.WARN,
        title=GROUP,
        found="A service failed 3 times in the last 30 days.",
        means="Windows runs this service in the background.",
        do=("Restart the PC.",),
        named=(named_finding(FIRST), named_finding(SECOND)),
    )
    return h.scan_of(
        [
            h.result(h.NAMES[0]),
            h.result(CHECK, group, h.finding(PLAIN_B), h.finding(PLAIN_C)),
            h.result(h.NAMES[2]),
            h.result(h.NAMES[3]),
        ]
    )


def finish(qapp):
    window = app.MainWindow(h.Scanner(grouped_scan()))
    window.start_scan()
    assert h.wait_until(qapp, lambda: not window.is_scanning())
    return window


def title_of(row):
    return next(
        label.text()
        for label in row.findChildren(QLabel)
        if label.objectName() == "title"
    )


def rows(window):
    return [title_of(row) for row in window.checks.rows()]


def open_titles(window):
    return [title_of(row) for row in window.checks.rows() if row.is_open()]


def open_row(window, title):
    (row,) = [r for r in window.checks.rows() if title_of(r) == title]
    row.set_open(True)


def test_a_row_after_the_group_stays_open_when_names_are_shown(qapp):
    window = finish(qapp)
    try:
        assert rows(window) == [GROUP, PLAIN_B, PLAIN_C]
        open_row(window, PLAIN_B)
        window.switch.click()  # hiding off: the group becomes two rows
        assert rows(window) == [FIRST, SECOND, PLAIN_B, PLAIN_C]
        assert open_titles(window) == [PLAIN_B]
    finally:
        window.close()
        h.pump(qapp)


def test_a_row_after_the_names_stays_open_when_the_group_returns(qapp):
    window = finish(qapp)
    try:
        window.switch.click()
        open_row(window, PLAIN_B)
        window.switch.click()  # hiding on: two rows become the group
        assert rows(window) == [GROUP, PLAIN_B, PLAIN_C]
        assert open_titles(window) == [PLAIN_B]
    finally:
        window.close()
        h.pump(qapp)


def test_a_named_row_opens_the_group_that_now_holds_it(qapp):
    window = finish(qapp)
    try:
        window.switch.click()
        open_row(window, SECOND)
        window.switch.click()
        assert open_titles(window) == [GROUP]
    finally:
        window.close()
        h.pump(qapp)


def test_an_open_group_leaves_no_other_finding_open_when_it_splits(qapp):
    window = finish(qapp)
    try:
        open_row(window, GROUP)
        window.switch.click()
        assert open_titles(window) == []
    finally:
        window.close()
        h.pump(qapp)


def test_the_identity_is_not_shown_or_printed(qapp):
    window = finish(qapp)
    try:
        window.switch.click()
        shown = h.texts(window)
        item = window.checks.rows()[0].finding
        assert item.key
        assert str(item.key) not in " ".join(shown)
        assert "key" not in repr(item)
    finally:
        window.close()
        h.pump(qapp)
