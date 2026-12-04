"""Both views show the same texts, and hiding off shows real names.

Done means 4 and 5 of ticket 11, for all four checks: with hiding off
the report names each unlisted service, program, device and disk as
Windows gives it; the window and text mode show the same titles,
"Found" lines and reason lines, with hiding on and off; and with hiding
on no PowerShell or exception text reaches either view.

Review round 11 (R11-C1): both views also show the same verdict
sentence and, for each finding, the same steps in the same order.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest
import test_scan
import windowhelpers as h
from builders import app_crash, device, disk, ok, service_failure
from PySide6.QtWidgets import QLabel

from streammedic import scan, textview, verdict
from streammedic.model import Light, Severity
from streammedic.powershell import could_not_check
from streammedic.window import app, theme, verdictlight

NAMES = {
    "Crashes": "garagebox.exe",
    "Services": "Garage Box Sync",
    "Devices": "Garage Box Radio",
    "Disk and memory": "Garage Box Drive 7",
}
POWERSHELL_TEXT = "Access to the share GARAGE-NAS was denied"
EXCEPTION_TEXT = "traceback from GARAGE-NAS"


def named_scan():
    checks = test_scan.fake_checks(
        crashes=ok([app_crash(NAMES["Crashes"])] * 6),
        services=ok([service_failure(NAMES["Services"])] * 9),
        devices=ok([device(NAMES["Devices"], "Bluetooth", "Error", 43)]),
        disk=ok([disk(NAMES["Disk and memory"], "Warning")]),
    )
    return scan.Scan(checks, scan.collect_all(checks))


def failing_scan():
    def raises(runner):
        raise RuntimeError(EXCEPTION_TEXT)

    checks = test_scan.fake_checks(
        crashes=could_not_check(POWERSHELL_TEXT),
        services=raises,
        devices=ok([device(NAMES["Devices"], "Bluetooth", "Error", 43)]),
    )
    return scan.Scan(checks, scan.collect_all(checks))


def text_mode(finished, hidden):
    report = scan.report_of(finished, hidden)
    written = []
    assert textview.print_report(report, written.append) == 0
    texts = []
    for line in written[0].splitlines():
        if line.startswith("  [") and "] " in line:
            texts.append(line.split("] ", 1)[1])
        elif line.startswith("    Found: "):
            texts.append(line.removeprefix("    Found: "))
        elif ": Could not check. " in line:
            texts.append(line.split(": Could not check. ", 1)[1])
    return sorted(texts), written[0]


_STEP = re.compile(r"^ {6}\d+\. (.*)$")


def text_details(finished, hidden):
    """The verdict and each finding's title, Found line and steps."""
    report = scan.report_of(finished, hidden)
    written = []
    assert textview.print_report(report, written.append) == 0
    lines = written[0].splitlines()
    sentence = lines[0].removeprefix("Verdict: ").split(". ", 1)[1]
    findings = []
    for line in lines[1:]:
        step = _STEP.match(line)
        if line.startswith("  [") and "] " in line:
            findings.append([line.split("] ", 1)[1], None, []])
        elif line.startswith("    Found: "):
            findings[-1][1] = line.removeprefix("    Found: ")
        elif step:
            findings[-1][2].append(step.group(1))
    return sentence, sorted((t, f, tuple(d)) for t, f, d in findings)


def window_details(qapp, finished, hidden):
    """The verdict and each opened row's title, Found line and steps."""
    window = app.MainWindow(h.Scanner(finished))
    try:
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        if not hidden:
            window.switch.click()
        h.open_all(window)
        sentence = f"{window.sentence.text()} {window.subline.text()}"
        findings = []
        for row in window.checks.rows():
            labels = row.findChildren(QLabel)

            def shown(name, labels=labels):
                return [x.text() for x in labels if x.objectName() == name]

            (title,) = shown("title")
            (found,) = shown("found")
            findings.append((title, found, tuple(shown("step"))))
        return sentence, sorted(findings)
    finally:
        window.close()
        h.pump(qapp)


def window_texts(qapp, finished, hidden):
    window = app.MainWindow(h.Scanner(finished))
    try:
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        if not hidden:
            window.switch.click()
        labels = window.findChildren(QLabel)
        texts = [
            label.text()
            for label in labels
            if label.objectName() in ("title", "found")
        ]
        texts += [
            label.text().removeprefix("Could not check. ")
            for label in labels
            if label.objectName() == "reason"
        ]
        return sorted(texts), " ".join(label.text() for label in labels)
    finally:
        window.close()
        h.pump(qapp)


def test_hiding_off_shows_the_real_name_for_every_check():
    report = scan.report_of(named_scan(), hidden=False).shown()
    for result in report.results:
        shown = " ".join(f.title + " " + f.found for f in result.findings)
        assert NAMES[result.name] in shown, result.name


def test_hiding_on_shows_none_of_the_real_names():
    _texts, printed = text_mode(named_scan(), hidden=True)
    for name in NAMES.values():
        assert "Garage" not in printed, name


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
@pytest.mark.parametrize("make", [named_scan, failing_scan])
def test_the_window_and_text_mode_show_the_same_texts(qapp, hidden, make):
    finished = make()
    in_window, _ = window_texts(qapp, finished, hidden)
    in_text, _ = text_mode(finished, hidden)
    assert in_window and in_window == in_text


def test_with_hiding_on_no_powershell_or_exception_text_reaches_a_view(qapp):
    finished = failing_scan()
    _, on_screen = window_texts(qapp, finished, hidden=True)
    _, printed = text_mode(finished, hidden=True)
    for shown in (on_screen, printed):
        assert "GARAGE" not in shown and "Garage" not in shown
        assert "traceback" not in shown and "share" not in shown


def test_with_hiding_off_the_powershell_reason_is_shown():
    _, printed = text_mode(failing_scan(), hidden=False)
    assert POWERSHELL_TEXT in printed
    assert EXCEPTION_TEXT not in printed


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
@pytest.mark.parametrize("make", [named_scan, failing_scan])
def test_the_window_and_text_mode_show_the_same_verdict_and_steps(
    qapp, hidden, make
):
    finished = make()
    in_window = window_details(qapp, finished, hidden)
    in_text = text_details(finished, hidden)
    assert in_window[1] and all(steps for _, _, steps in in_window[1])
    assert in_window == in_text


def test_the_comparison_sees_a_dropped_step(qapp, monkeypatch):
    finished = named_scan()
    in_window = window_details(qapp, finished, hidden=True)
    lines_of = textview._finding_lines
    monkeypatch.setattr(
        textview, "_finding_lines", lambda item: lines_of(item)[:-1]
    )
    assert text_details(finished, hidden=True) != in_window


def test_the_comparison_sees_another_verdict(qapp, monkeypatch):
    finished = named_scan()
    in_window = window_details(qapp, finished, hidden=True)

    def other_words(report):
        words = verdict.of_report(report)
        return SimpleNamespace(
            lamp=words.lamp, sentence="Everything is fine.", line=words.line
        )

    monkeypatch.setattr(
        textview,
        "verdict",
        SimpleNamespace(
            of_report=other_words,
            light_word=verdict.light_word,
            of_check=verdict.of_check,
        ),
    )
    assert text_details(finished, hidden=True) != in_window


# The hues, in degrees, each verdict word stands for, written out here
# and not taken from the palette, so a palette change is caught. Red
# wraps round 0, so its range is given from -20.
VERDICT_HUES = {"Green": (80, 160), "Yellow": (30, 65), "Red": (-20, 20)}
# Below this the colour is too grey to be any of them.
LEAST_SATURATION = 0.4


def lamp_scans():
    warning = h.finding("Example Part has a problem", Severity.WARN)
    problem = h.finding("Example Part has a problem", Severity.BAD)
    return {
        "Green": h.healthy(),
        "Yellow": h.scan_of([h.result(h.NAMES[0], warning)]),
        "Red": h.scan_of([h.result(h.NAMES[0], problem)]),
    }


def text_word(finished):
    """The verdict word the text view prints."""
    _, printed = text_mode(finished, hidden=True)
    return printed.splitlines()[0].removeprefix("Verdict: ").split(".", 1)[0]


def has_hue_of(colour, word):
    """True when ``colour`` is a clear colour in the hue range of ``word``."""
    low, high = VERDICT_HUES[word]
    hue = colour.hsvHue()
    if hue > 180:
        hue -= 360
    return colour.hsvSaturationF() >= LEAST_SATURATION and low <= hue <= high


def light_colour(qapp, finished):
    """The colour the window's light shows, read from what it draws."""
    window = app.MainWindow(h.Scanner(finished))
    try:
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        image = window.light.grab().toImage()
        lit = [
            image.pixelColor(
                round(verdictlight.LAMP_X * verdictlight.SCALE),
                round(y * verdictlight.SCALE),
            )
            for y in verdictlight.LAMP_Y
        ]
        (colour,) = [c for c in lit if c.name() != theme.PAPER.lower()]
        return colour
    finally:
        window.close()
        h.pump(qapp)


@pytest.mark.parametrize("word", ["Green", "Yellow", "Red"])
def test_the_text_view_and_the_light_show_the_same_colour(qapp, word):
    finished = lamp_scans()[word]
    assert text_word(finished) == word
    assert has_hue_of(light_colour(qapp, finished), word)


def test_the_comparison_sees_a_light_of_another_colour(qapp, monkeypatch):
    finished = lamp_scans()["Red"]
    monkeypatch.setattr(
        verdictlight,
        "LAMPS",
        ((Light.RED, theme.LAMP_GREEN),) + verdictlight.LAMPS[1:],
    )
    assert not has_hue_of(light_colour(qapp, finished), text_word(finished))
