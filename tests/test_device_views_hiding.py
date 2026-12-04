"""With hiding on, no view can show a device's own name (review round 4, U4).

Before, hiding device names depended on the caller: only a report built
with ``hide_device_names=True`` held the table-made text, and a view
handed a report built the default way printed the real name. Now every
device finding carries the table-made text in its own fields and the
real text apart; each view picks by the hiding switch, and with hiding
on it never reaches the real text, whatever report it is handed.

No general hiding runs over the text any more: only the
choice of text keeps the name off the screen.
"""

from __future__ import annotations

import dataclasses

import test_scan
import windowhelpers as h
from builders import device, ok

from PySide6.QtWidgets import QLabel, QWidget

from streammedic import scan, textview
from streammedic.window import app

NAME = "Robin's Headphones"


def hostile_report():
    """A report built the default way, from a device with a person's name."""
    records = [
        {
            **device(NAME, "Bluetooth", "Error", 43, "BTHENUM"),
            "manufacturer": "Robin's Lab",
        },
        device(NAME + " 2", "Bluetooth", "Error", 43, "BTHENUM"),
    ]
    checks = test_scan.fake_checks(devices=ok(records))
    collected = scan.collect_all(checks)
    return checks, scan.build_report(checks, collected, hidden=False)


def printed(report, hidden):
    written = []
    view = dataclasses.replace(report, hidden=hidden)
    code = textview.print_report(view, written.append)
    assert code == 0
    return "".join(written)


def test_review_u4_text_view_with_hiding_on_never_prints_the_name():
    _, report = hostile_report()
    text = printed(report, hidden=True)
    assert "Robin" not in text
    assert "2 Bluetooth devices have a driver problem" in text


def test_text_view_with_hiding_off_prints_each_name():
    _, report = hostile_report()
    text = printed(report, hidden=False)
    assert f"A device has a driver problem: {NAME}" in text
    assert f"A device has a driver problem: {NAME} 2" in text
    assert "Two things need attention." in text


def test_text_view_render_report_with_hiding_on_never_shows_the_name():
    _, report = hostile_report()
    view = dataclasses.replace(report, hidden=True)
    assert "Robin" not in textview.render_report(view)


def _window_texts(qapp, monkeypatch, hidden):
    checks, report = hostile_report()
    finished = scan.Scan(checks, scan.collect_all(checks))
    # The window is handed the report built the default way, with the
    # real names in it, whatever the switch says.
    monkeypatch.setattr(
        app.scan,
        "report_of",
        lambda done, hidden=True, show_all=False: dataclasses.replace(
            report, hidden=hidden
        ),
    )
    window = app.MainWindow(h.Scanner(finished))
    try:
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        if not hidden:
            window.switch.click()
            h.pump(qapp)
        h.open_all(window)
        found = [label.text() for label in window.findChildren(QLabel)]
        for widget in window.findChildren(QWidget):
            found += [widget.accessibleName(), widget.accessibleDescription()]
        found.append(window.sentence.text())
        return found
    finally:
        window.close()
        h.pump(qapp)


def test_review_u4_window_with_hiding_on_never_shows_the_name(
    qapp, monkeypatch
):
    found = _window_texts(qapp, monkeypatch, hidden=True)
    assert not [text for text in found if "Robin" in text]
    assert "2 Bluetooth devices have a driver problem" in found


def test_window_with_hiding_off_shows_each_name(qapp, monkeypatch):
    found = _window_texts(qapp, monkeypatch, hidden=False)
    assert f"A device has a driver problem: {NAME}" in found
    assert "Two things need attention." in found
