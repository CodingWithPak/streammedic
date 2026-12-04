"""The window: each state, selecting a finding, the switch, plain text."""

import re

import pytest
import windowhelpers as h
from identities import HOME, SAM_VALUES
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from streammedic import scan
from streammedic.model import Light, Severity
from streammedic import model, verdict
from streammedic.window import app, workingmark


@pytest.fixture
def make(qapp):
    """Build windows and close every one at the end of the test."""
    windows = []

    def build(finished, hold=False):
        scanner = h.Scanner(finished, hold=hold)
        window = app.MainWindow(scanner)
        windows.append((window, scanner))
        window.start_scan()
        return window, scanner

    yield build
    for window, scanner in windows:
        scanner.release.set()
        window.close()
        h.pump(qapp)


def settle(qapp, window):
    assert h.wait_until(qapp, lambda: not window.is_scanning())


# --- the designed states ----------------------------------------------


def test_scanning_shows_the_mark_and_one_short_line(qapp, make):
    window, scanner = make(h.healthy(), hold=True)
    h.pump(qapp, 0.05)
    assert window.sentence.text() == verdict.SCANNING
    assert window.mark.isVisibleTo(window)
    assert not window.light.isVisibleTo(window)
    assert window.checks.rows() == [] and window.checks.bands == []
    shown = " ".join(h.texts(window))
    assert "%" not in shown


def test_healthy_says_so_with_four_quiet_lines(qapp, make):
    window, _ = make(h.healthy())
    settle(qapp, window)
    assert window.sentence.text() == "This PC looks healthy."
    assert window.subline.text() == "4 of 4 checks ran."
    assert window.light.lit() is Light.GREEN
    assert window.checks.rows() == []
    shown = h.texts(window)
    assert shown.count("All good here.") == 4
    for name in h.NAMES:
        assert name in shown
    assert not window.mark.isVisibleTo(window)


def test_problems_found_lists_worst_first_under_check_names(qapp, make):
    window, _ = make(h.two_problems())
    settle(qapp, window)
    assert window.sentence.text() == "Two things need attention."
    assert window.subline.text() == "4 of 4 checks ran."
    assert window.light.lit() is Light.RED
    names = [band.result_name for band in window.checks.bands]
    assert names[:2] == ["Services", "Devices"]  # bad, then warning
    titles = [row.finding.title for row in window.checks.rows()]
    assert titles == [
        "Example Service keeps stopping",
        "Example Adapter has a driver problem",
    ]
    shown = h.texts(window)
    assert "Found about Example Service keeps stopping." in shown
    assert "Problem" in shown and "Warning" in shown


def test_one_finding_reads_in_the_singular(qapp, make):
    one = h.scan_of([h.result("Services", h.finding()), h.result("Disks")])
    window, _ = make(one)
    settle(qapp, window)
    assert window.sentence.text() == "One thing needs attention."
    assert window.light.lit() is Light.YELLOW


def test_a_failed_scan_says_so_and_offers_scan_again(qapp, make):
    def boom():
        raise RuntimeError("secret detail from windows")

    window, scanner = make(boom)
    settle(qapp, window)
    assert window.sentence.text() == verdict.FAILED
    assert window.subline.text() == verdict.FAILED_LINE
    assert window.light.lit() is None
    assert window.again.isEnabled() and window.again.text() == "Scan again"
    assert "secret detail" not in " ".join(h.texts(window))
    assert window.checks.bands == []


def test_every_check_could_not_run(qapp, make):
    window, _ = make(h.all_could_not())
    settle(qapp, window)
    assert window.sentence.text() == verdict.NOTHING_CHECKED
    assert window.subline.text() == "0 of 4 checks ran."
    assert window.light.lit() is None
    shown = h.texts(window)
    for name in h.NAMES:
        assert f"Could not check. {name} was refused" not in shown
    assert f"Could not check. {model.HIDDEN_REASON}" in shown
    window.switch.click()
    shown = h.texts(window)
    for name in h.NAMES:
        assert f"Could not check. {name} was refused" in shown


def test_one_check_that_could_not_run_says_why_but_is_not_a_failure(
    qapp, make
):
    mixed = h.scan_of(
        [
            h.result("Crashes", reason="Access was denied"),
            h.result("Services"),
        ]
    )
    window, _ = make(mixed)
    settle(qapp, window)
    assert window.sentence.text() == verdict.CLEAN_SO_FAR
    assert window.subline.text() == "1 of 2 checks ran."
    assert "Could not check. Access was denied" not in h.texts(window)
    window.switch.click()
    assert "Could not check. Access was denied" in h.texts(window)


def test_scan_again_runs_a_fresh_scan_and_replaces_the_screen(qapp, make):
    window, scanner = make(h.healthy())
    settle(qapp, window)
    scanner.finished = h.two_problems()
    window.again.click()
    settle(qapp, window)
    assert scanner.calls == 2
    assert window.sentence.text() == "Two things need attention."


# --- selecting a finding ----------------------------------------------


def test_steps_are_hidden_until_a_finding_is_selected(qapp, make):
    window, _ = make(h.two_problems())
    settle(qapp, window)
    assert not any("Step 1" in text for text in h.texts(window))
    row = window.checks.rows()[0]
    assert not row.is_open()
    QTest.mouseClick(row.header, Qt.LeftButton)
    assert row.is_open()
    shown = h.texts(window)
    assert "What Example Service keeps stopping means." in shown
    assert "Step 1 for Example Service keeps stopping." in shown
    assert "Step 2 for Example Service keeps stopping." in shown
    assert "1." in shown and "2." in shown
    QTest.mouseClick(row.header, Qt.LeftButton)
    assert not row.is_open()


@pytest.mark.parametrize("key", [Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter])
def test_a_finding_opens_from_the_keyboard(qapp, make, key):
    window, _ = make(h.two_problems())
    settle(qapp, window)
    row = window.checks.rows()[1]
    QTest.keyClick(row.header, key)
    assert row.is_open()
    assert "Step 1 for Example Adapter has a driver problem." in h.texts(
        window
    )


def test_every_control_can_take_keyboard_focus_in_screen_order(qapp, make):
    window, _ = make(h.two_problems())
    settle(qapp, window)
    headers = [row.header for row in window.checks.rows()]
    wanted = headers + [window.switch, window.again]
    for control in wanted:
        assert control.focusPolicy() == Qt.StrongFocus
    order, widget = [], headers[0]
    for _ in range(40):
        if widget in wanted and widget not in order:
            order.append(widget)
        widget = widget.nextInFocusChain()
    assert order == wanted


def test_open_findings_stay_open_when_the_switch_is_flipped(qapp, make):
    window, _ = make(h.two_problems())
    settle(qapp, window)
    window.checks.rows()[0].set_open(True)
    window.switch.click()
    rows = window.checks.rows()
    assert rows[0].is_open() and not rows[1].is_open()


# --- the stream-safe switch -------------------------------------------


def test_the_switch_is_on_at_every_start(qapp, make):
    window, _ = make(h.healthy())
    assert window.switch.isChecked()
    assert window.switch.text() == "Hide personal details"


def test_flipping_the_switch_re_renders_without_scanning_again(qapp, make):
    window, scanner = make(h.personal())
    settle(qapp, window)
    h.open_all(window)
    hidden = h.texts(window)
    window.switch.click()
    assert not window.switch.isChecked()
    shown = h.texts(window)
    window.switch.click()
    assert h.texts(window) != shown
    assert scanner.calls == 1
    assert hidden != shown


def test_with_the_switch_on_no_personal_detail_is_in_any_text(qapp, make):
    window, _ = make(h.personal())
    settle(qapp, window)
    h.open_all(window)
    assert window.switch.isChecked()
    joined = "\n".join(h.texts(window))
    assert "A service keeps stopping" in joined
    assert HOME not in joined
    assert "EXAMPLE-PC" not in joined
    assert "samsm" not in joined.lower()
    assert not re.search(r"\bsam\b", joined, re.IGNORECASE)


def test_with_the_switch_off_the_personal_details_appear(qapp, make):
    window, _ = make(h.personal())
    settle(qapp, window)
    window.switch.click()
    h.open_all(window)
    joined = "\n".join(h.texts(window))
    assert HOME in joined
    assert "EXAMPLE-PC" in joined
    assert re.search(r"\bsam\b", joined)


def test_a_scan_that_ends_with_the_switch_off_is_shown_unhidden(qapp, make):
    window, scanner = make(h.personal(), hold=True)
    window.switch.click()  # off while the scan runs
    scanner.release.set()
    settle(qapp, window)
    h.open_all(window)
    assert "EXAMPLE-PC" in " ".join(h.texts(window))


def test_if_hiding_fails_nothing_is_shown(qapp, make, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("could not hide")

    window, _ = make(h.personal())
    settle(qapp, window)
    real = scan.report_of

    def hiding_breaks(finished, hidden=True, show_all=False):
        if hidden:
            broken()
        return real(finished, hidden, show_all=show_all)

    monkeypatch.setattr(scan, "report_of", hiding_breaks)
    window.switch.click()  # off: no hiding, shows the text
    assert window.checks.bands
    window.switch.click()  # on: hiding fails, so nothing is shown
    assert window.sentence.text() == verdict.HIDE_FAILED
    assert window.checks.bands == []
    joined = "\n".join(h.texts(window))
    assert "EXAMPLE-PC" not in joined and HOME not in joined


# --- Scan again while scanning ----------------------------------------


def test_scan_again_is_disabled_while_scanning_and_ignored(qapp, make):
    window, scanner = make(h.healthy(), hold=True)
    h.pump(qapp, 0.05)
    assert window.is_scanning()
    assert not window.again.isEnabled()
    window.again.click()
    window.start_scan()
    h.pump(qapp, 0.05)
    assert scanner.calls == 1
    scanner.release.set()
    settle(qapp, window)
    assert window.again.isEnabled()
    window.again.click()
    h.pump(qapp, 0.05)
    assert scanner.calls == 2


# --- plain text only --------------------------------------------------


def test_text_from_windows_is_shown_literally_never_as_markup(qapp, make):
    markup = "<b>bold</b> <a href='x'>link</a> &amp; <img src='y'>"
    evil = h.finding(markup, Severity.BAD)
    window, _ = make(h.scan_of([h.result("Crashes", evil)]))
    settle(qapp, window)
    h.open_all(window)
    labels = window.findChildren(QLabel)
    assert markup in [label.text() for label in labels]
    for label in labels:
        assert label.textFormat() == Qt.PlainText, label.objectName()
        assert label.textInteractionFlags() == Qt.NoTextInteraction


def test_a_reason_with_markup_is_plain_text_too(qapp, make):
    reason = "<h1>Reason</h1>"
    window, _ = make(h.scan_of([h.result("Crashes", reason=reason)]))
    settle(qapp, window)
    window.switch.click()
    assert f"Could not check. {reason}" in h.texts(window)
    for label in window.findChildren(QLabel):
        assert label.textFormat() == Qt.PlainText


# --- the working mark -------------------------------------------------


def test_the_mark_moves_while_scanning_and_stops_after(
    qapp, make, monkeypatch
):
    monkeypatch.setattr(workingmark, "motion_allowed", lambda: True)
    window, scanner = make(h.healthy(), hold=True)
    h.pump(qapp, 0.05)
    assert window.mark.is_moving() and not window.mark.is_still()
    scanner.release.set()
    settle(qapp, window)
    assert not window.mark.is_moving()


def test_with_windows_animations_off_the_mark_is_drawn_still(
    qapp, make, monkeypatch
):
    monkeypatch.setattr(workingmark, "motion_allowed", lambda: False)
    window, _ = make(h.healthy(), hold=True)
    h.pump(qapp, 0.05)
    assert window.mark.is_still() and not window.mark.is_moving()


def test_the_light_has_one_lamp_lit_for_each_verdict(qapp, make):
    window, _ = make(h.two_problems())
    settle(qapp, window)
    assert window.light.lit() is Light.RED
    yellow = h.scan_of([h.result("Services", h.finding())])
    window2, _ = make(yellow)
    settle(qapp, window2)
    assert window2.light.lit() is Light.YELLOW


# --- window frame -----------------------------------------------------


def test_title_and_sizes(qapp, make):
    window, _ = make(h.healthy())
    assert window.windowTitle() == "StreamMedic"
    assert window.minimumWidth() >= 560 and window.minimumHeight() >= 480
    assert window.width() > window.minimumWidth()


def test_the_default_scan_runs_the_real_checks_with_the_cancel_signal(
    qapp, monkeypatch
):
    import threading

    seen = {}

    def fake_scan_pc(checks=scan.CHECKS, cancel=None):
        seen["checks"] = checks
        seen["cancel"] = cancel
        return h.healthy()

    monkeypatch.setattr(scan, "scan_pc", fake_scan_pc)
    window = app.MainWindow()  # no scan function given: the real one
    window.start_scan()
    assert h.wait_until(qapp, lambda: not window.is_scanning())
    assert seen["checks"] is scan.CHECKS
    assert isinstance(seen["cancel"], threading.Event)
    assert window.sentence.text() == "This PC looks healthy."
    window.close()


# --- the focusable part of a row has a name (verifier finding V4) ----


def test_v4_the_focusable_part_of_a_row_is_named_with_title_and_level(qapp):
    window = h.start(qapp, h.Scanner(h.two_problems()))
    try:
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        headers = [row.header for row in window.checks.rows()]
        names = sorted(header.accessibleName() for header in headers)
        assert names == [
            "Example Adapter has a driver problem, Warning",
            "Example Service keeps stopping, Problem",
        ]
    finally:
        window.close()


def test_v4_the_row_name_is_the_hidden_text_when_stream_safe(qapp):
    window = h.start(qapp, h.Scanner(h.personal()))
    try:
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        names = [row.header.accessibleName() for row in window.checks.rows()]
        names += [row.accessibleName() for row in window.checks.rows()]
        assert names
        for name in names:
            for value in SAM_VALUES:
                assert value.casefold() not in name.casefold(), name
    finally:
        window.close()
