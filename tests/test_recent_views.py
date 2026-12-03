"""Ticket 28 in the views: the text mode, the command line, the window.

Both views place the sentences ``verdict`` gives them; the window has a
"Show all results" switch and the text mode a ``--show-all`` option.
"""

from __future__ import annotations

import dataclasses
import io
from datetime import timedelta

import pytest
import test_scan
import windowhelpers as h
from builders import app_crash, ok, service_failure
from identities import HOME
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget
from test_recent import TAKEN, aged, printed, timed

from pchealth import __main__ as entry
from pchealth import scan, verdict
from pchealth.model import Finding, Light, Note, Severity
from pchealth.window import app, theme

HINT = "Use --show-all to see older results."


def three_kinds():
    """An all-dropped check, a mixed check and a failed check, with notes."""
    return timed(
        [
            h.result(
                h.NAMES[0], aged("Old crash", Severity.BAD, days=12)
            ).with_note(Note.INCOMPLETE),
            h.result(
                h.NAMES[1],
                aged("New stop", days=1),
                aged("Old stop", days=20),
            ).with_note(Note.INCOMPLETE),
            h.result(h.NAMES[2], reason="Refused"),
            h.result(h.NAMES[3]),
        ]
    )


# --- the text mode ------------------------------------------------------


def text_contents(text):
    """Each check's lines as a person reads them, prefixes removed."""
    checks, name = {}, None
    for line in text.splitlines()[1:]:
        if not line or line == HINT:
            name = None
        elif not line.startswith(" "):
            name, _, rest = line.partition(":")
            rest = rest.strip()
            if rest.startswith("could not check. "):
                rest = "Could not check. " + rest[len("could not check. ") :]
            checks[name] = [rest] if rest else []
        elif line.startswith("  [") and "] " in line:
            checks[name].append(line.split("] ", 1)[1])
        elif line.startswith("  Note: "):
            checks[name].append(line.removeprefix("  Note: "))
        elif not line.startswith("   "):
            checks[name].append(line.strip())
    return checks


def test_each_kind_of_check_prints_its_place_and_notes():
    text = printed(three_kinds())
    lines = text.splitlines()
    note = "  Note: " + Note.INCOMPLETE.value
    crashes = lines.index(
        "Crashes: Nothing new in the last 7 days. "
        "One older problem is hidden."
    )
    assert lines[crashes + 1] == note
    services = lines.index("Services:")
    tail = lines[services:]
    added = tail.index("  One older warning is hidden.")
    assert tail[added + 1] == note
    assert "  [Warning] New stop" in tail[:added]
    assert "Old stop" not in text and "Old crash" not in text
    assert "Devices: could not check." in text
    assert all(block for block in text_contents(text).values())


def test_the_hint_ends_the_output_only_when_something_is_hidden():
    finished = three_kinds()
    assert printed(finished).endswith(f"\n\n{HINT}\n")
    assert HINT not in printed(finished, show_all=True)
    recent = timed([h.result(h.NAMES[0], aged("New", days=1))])
    assert HINT not in printed(recent)


def run_main(argv, monkeypatch):
    monkeypatch.setattr(scan, "utc_now", lambda: TAKEN)
    # Nine failures on Nov 10, ten days before the scan.
    checks = test_scan.fake_checks(
        services=ok([service_failure("Example Sync", day=10)] * 9)
    )
    out = io.StringIO()
    code = entry.main(argv, out, checks=checks, window=lambda: 9)
    return code, out.getvalue()


def test_text_mode_hides_older_results_unless_show_all(monkeypatch):
    code, recent = run_main(["--text"], monkeypatch)
    assert code == 0
    assert "Services: Nothing new in the last 7 days." in recent
    assert recent.endswith(f"\n\n{HINT}\n")
    code, everything = run_main(["--text", "--show-all"], monkeypatch)
    assert code == 0
    assert "  [Problem] " in everything and HINT not in everything
    assert recent != everything


def test_show_all_without_text_prints_the_usage(monkeypatch):
    code, text = run_main(["--show-all"], monkeypatch)
    assert code == 0 and "usage" in text.lower()
    code, text = run_main(["--help"], monkeypatch)
    assert "--show-all" in text


# --- the window ---------------------------------------------------------


@pytest.fixture
def make(qapp):
    """Build windows and close every one at the end of the test."""
    windows = []

    def build(finished):
        scanner = h.Scanner(finished)
        window = app.MainWindow(scanner)
        windows.append(window)
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        return window, scanner

    yield build
    for window in windows:
        window.close()
        h.pump(qapp)


def window_contents(window):
    """Each band's texts, in order: the same reading as ``text_contents``."""
    kept = ("title", "okline", "reason", "note")
    return {
        band.result_name: [
            label.text()
            for label in band.findChildren(QLabel)
            if label.objectName() in kept
        ]
        for band in window.checks.bands
    }


def test_both_views_show_the_same_contents_for_each_check(qapp, make):
    finished = three_kinds()
    window, _ = make(finished)
    in_window = window_contents(window)
    assert in_window == text_contents(printed(finished))
    assert all(in_window.values())


def test_the_show_all_switch_is_off_and_scans_nothing(qapp, make):
    window, scanner = make(three_kinds())
    assert window.show_all.text() == "Show all results"
    assert not window.show_all.isChecked()
    assert "Old crash" not in h.texts(window)
    window.show_all.click()
    assert "Old crash" in h.texts(window)
    window.show_all.click()
    assert "Old crash" not in h.texts(window)
    assert scanner.calls == 1
    window.show_all.click()
    window.again.click()
    assert h.wait_until(qapp, lambda: not window.is_scanning())
    assert scanner.calls == 2 and window.show_all.isChecked()
    assert "Old crash" in h.texts(window)


def test_a_new_window_starts_with_show_all_off(qapp, make):
    first, _ = make(three_kinds())
    first.show_all.click()
    second, _ = make(three_kinds())
    assert not second.show_all.isChecked()


def test_the_show_all_switch_follows_the_hiding_switch_in_tab_order(
    qapp, make
):
    window, _ = make(three_kinds())
    assert window.show_all.focusPolicy() == Qt.StrongFocus
    assert window.switch.nextInFocusChain() is window.show_all
    assert window.show_all.nextInFocusChain() is window.again


def open_titles(window):
    return [r.finding.title for r in window.checks.rows() if r.is_open()]


def test_an_open_row_keeps_its_finding_when_show_all_is_switched(qapp, make):
    finished = timed(
        [
            h.result(
                h.NAMES[0],
                aged("Old and serious", Severity.BAD, days=10),
                aged("Opened", days=1),
                aged("Other", days=2),
            )
        ]
    )
    window, _ = make(finished)
    (row,) = [r for r in window.checks.rows() if r.finding.title == "Opened"]
    row.set_open(True)
    for _ in range(2):
        window.show_all.click()
        assert open_titles(window) == ["Opened"]


def grouped(old_name, new_name):
    """A finding whose two named members are one older and one recent.

    The older member is the more severe, so it sorts first and holds
    the lower key: renumbering keys after the drop would move the
    recent member onto it.
    """
    old = aged(f"Sync for {old_name} keeps stopping", Severity.BAD, days=12)
    new = aged(f"Sync for {new_name} keeps stopping", days=1)
    own = aged("A service keeps stopping", days=1)
    return dataclasses.replace(own, named=(old, new))


def test_an_open_group_member_keeps_its_finding_with_hiding_off(qapp, make):
    finished = timed([h.result(h.NAMES[1], grouped("alex", "sam"))])
    window, _ = make(finished)
    window.switch.click()  # hiding off: one row per member
    (row,) = window.checks.rows()
    assert row.finding.title == "Sync for sam keeps stopping"
    row.set_open(True)
    for _ in range(2):
        window.show_all.click()
        assert open_titles(window) == ["Sync for sam keeps stopping"]


def every_text(window):
    texts = h.texts(window)
    for widget in window.findChildren(QWidget):
        texts += [widget.accessibleName(), widget.accessibleDescription()]
    return "\n".join(texts)


@pytest.mark.parametrize("show_all", [True, False], ids=["on", "off"])
def test_hiding_on_after_show_all_leaves_no_name(qapp, make, show_all):
    private = Finding(
        severity=Severity.WARN,
        title="Sync for sam keeps stopping",
        found=f"EXAMPLE-PC failed to open {HOME}.",
        means="It could not be read.",
        do=("Restart the PC.",),
        latest=TAKEN - timedelta(days=1),
    )
    own = dataclasses.replace(
        aged("A service keeps stopping", days=1), named=(private,)
    )
    finished = timed([h.result(h.NAMES[1], own)])
    window, _ = make(finished)
    window.switch.click()  # hiding off
    h.open_all(window)
    assert "EXAMPLE-PC" in every_text(window)
    if show_all:
        window.show_all.click()
    window.show_all.click()
    window.switch.click()  # hiding on
    joined = every_text(window)
    assert "EXAMPLE-PC" not in joined and "sam" not in joined
    assert HOME not in joined


def test_the_footer_fits_at_the_minimum_size(qapp, make):
    window, _ = make(three_kinds())
    window.resize(*theme.WINDOW_MIN)
    window.show()
    h.pump(qapp, 0.05)
    try:
        # The offscreen font draws text about twice as wide as Windows
        # does, so the labels' own widths are not compared here; the
        # controls must stay inside the window, in order, apart.
        for control in (window.switch, window.show_all, window.again):
            place = control.mapTo(window, control.rect().topLeft())
            assert place.x() >= 0 and control.isVisible()
            assert place.x() + control.width() <= window.width()
        right_of_switch = window.switch.geometry().right()
        assert window.show_all.geometry().left() > right_of_switch
        assert window.again.geometry().left() > (
            window.show_all.geometry().right()
        )
    finally:
        window.hide()


# --- fix round 1 --------------------------------------------------------


def crash_records(name, count, day):
    """``count`` crashes of the invented program ``name`` on ``day``."""
    return [app_crash(name, day=day, hour=i % 20) for i in range(count)]


def test_the_most_recent_repeat_crasher_is_always_a_finding():
    records = (
        crash_records("alder.exe", 10, day=3)
        + crash_records("birch.exe", 9, day=4)
        + crash_records("cedar.exe", 8, day=5)
        + crash_records("damson.exe", 7, day=19)
    )
    checks = test_scan.fake_checks(crashes=ok(records))
    finished = scan.Scan(checks, scan.collect_all(checks), taken=TAKEN)
    report = scan.report_of(finished, hidden=False).shown()
    titles = " ".join(item.title for item in report.findings)
    assert "damson.exe" in titles
    assert "Nothing new" not in printed(finished)
    # With names shown and no cutoff: the two busiest, and the newest
    # in the third place.
    everything = scan.report_of(finished, hidden=False, show_all=True)
    chosen = {
        name
        for item in everything.shown().findings
        for name in ("alder.exe", "birch.exe", "cedar.exe", "damson.exe")
        if name in item.title
    }
    assert chosen == {"alder.exe", "birch.exe", "damson.exe"}


def band_names(window):
    return [band.result_name for band in window.checks.bands]


def test_bands_are_ordered_by_what_they_show(qapp, make):
    finished = timed(
        [
            h.result(h.NAMES[0], aged("Old crash", Severity.BAD, days=12)),
            h.result(h.NAMES[1], reason="Refused"),
            h.result(h.NAMES[2]),
            h.result(h.NAMES[3], aged("New warning", days=1)),
        ]
    )
    window, _ = make(finished)
    assert band_names(window) == [
        h.NAMES[3],
        h.NAMES[1],
        h.NAMES[0],
        h.NAMES[2],
    ]
    window.show_all.click()
    # Today's order: by each check's status.
    assert band_names(window) == [
        h.NAMES[0],
        h.NAMES[3],
        h.NAMES[1],
        h.NAMES[2],
    ]


def test_a_shown_warning_sorts_below_a_current_problem(qapp, make):
    finished = timed(
        [
            h.result(
                h.NAMES[0],
                aged("Old crash", Severity.BAD, days=12),
                aged("New crash warning", days=1),
            ),
            h.result(h.NAMES[2], aged("Device problem", Severity.BAD)),
        ]
    )
    window, _ = make(finished)
    assert band_names(window) == [h.NAMES[2], h.NAMES[0]]


PRIVATE_SERVICE = "Garage Wren Sync"


def old_private_scan():
    """Nine failures of an unlisted service, 17 days before the scan."""
    checks = test_scan.fake_checks(
        services=ok([service_failure(PRIVATE_SERVICE, day=3)] * 9)
    )
    return scan.Scan(checks, scan.collect_all(checks), taken=TAKEN)


def test_show_all_in_text_mode_keeps_the_name_hidden(monkeypatch):
    monkeypatch.setattr(scan, "utc_now", lambda: TAKEN)
    checks = test_scan.fake_checks(
        services=ok([service_failure(PRIVATE_SERVICE, day=3)] * 9)
    )
    out = io.StringIO()
    assert entry.main(["--text", "--show-all"], out, checks=checks) == 0
    text = out.getvalue()
    assert "A service keeps stopping" in text
    assert "Garage" not in text and "Wren" not in text


def test_show_all_in_the_window_keeps_the_name_hidden(qapp, make):
    window, _ = make(old_private_scan())
    window.show_all.click()
    h.open_all(window)
    joined = every_text(window)
    assert window.switch.isChecked()
    assert "A service keeps stopping" in joined
    assert "Garage" not in joined and "Wren" not in joined


def test_the_window_headline_matches_the_text_verdict(qapp, make):
    finished = timed(
        [h.result(h.NAMES[0], aged("Old crash", Severity.BAD, days=12))]
    )
    window, _ = make(finished)
    shown = (
        f"Verdict: {verdict.light_word(window.light.lit())}. "
        f"{window.sentence.text()} {window.subline.text()}."
    )
    assert shown == printed(finished).splitlines()[0]
    assert "Nothing new" in shown and window.light.lit() is Light.RED
