"""The window shows the same device text as text mode (ticket 8)."""

import pytest
import test_scan
import windowhelpers as h
from builders import device, ok

from PySide6.QtWidgets import QLabel

from streammedic import scan, textview
from streammedic.window import app


def records():
    return [
        {
            **device("Robin's Radio", "Bluetooth", "Error", 31, "USB"),
            "manufacturer": "MediaTek, Inc. - Robin's lab",
        },
        {
            **device(None, "Unknown", "Error", 28, "PCI"),
            "manufacturer": "(Standard system devices)",
        },
    ]


@pytest.fixture
def finished():
    checks = test_scan.fake_checks(devices=ok(records()))
    return scan.Scan(checks, scan.collect_all(checks))


def window_device_texts(qapp, finished, hidden):
    window = app.MainWindow(h.Scanner(finished))
    try:
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        if not hidden:
            window.switch.click()
        (band,) = [
            b for b in window.checks.bands if b.result_name == "Devices"
        ]
        texts = []
        for row in band.rows:
            for name in ("title", "found"):
                (label,) = [
                    label
                    for label in row.header.findChildren(QLabel)
                    if label.objectName() == name
                ]
                texts.append(label.text())
        return texts
    finally:
        window.close()
        h.pump(qapp)


def text_mode_device_texts(finished, hidden):
    report = scan.build_report(finished.checks, finished.answers, hidden)
    written = []
    textview.print_report(report, written.append)
    lines = written[0].splitlines()
    block = lines[lines.index("Devices:") + 1 :]
    texts = []
    for line in block:
        if not line.startswith(" "):
            break
        if line.startswith("  [Warning] "):
            texts.append(line.removeprefix("  [Warning] "))
        elif line.startswith("    Found: "):
            texts.append(line.removeprefix("    Found: "))
    return texts


@pytest.mark.parametrize("hidden", [True, False], ids=["hidden", "shown"])
def test_the_window_shows_the_same_device_text_as_text_mode(
    qapp, finished, hidden
):
    in_window = window_device_texts(qapp, finished, hidden)
    in_text = text_mode_device_texts(finished, hidden)
    assert len(in_window) == 4
    assert sorted(in_window) == sorted(in_text)


def test_the_window_stream_safe_device_text_is_maker_and_kind(qapp, finished):
    texts = window_device_texts(qapp, finished, hidden=True)
    assert "A MediaTek Bluetooth adapter has a driver problem" in texts
    assert "An unidentified device has no driver installed" in texts
    assert not any("Robin" in text for text in texts)
