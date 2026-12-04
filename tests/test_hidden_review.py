"""The review findings W1 to W4 and design points D2, D3, D6 (ticket 11)."""

from __future__ import annotations

import io

import pytest
import test_scan
import windowhelpers as h
from builders import app_crash, device, disk, ok, service_failure, volume
from identities import win
from PySide6.QtWidgets import QLabel

from streammedic import __main__, scan, textview
from streammedic.model import NotSafeError
from streammedic.powershell import could_not_check
from streammedic.rules import crashes, disk_memory, services
from streammedic.window import app


def finished_of(**records):
    checks = test_scan.fake_checks(**records)
    return scan.Scan(checks, scan.collect_all(checks))


def hidden_text(**records) -> str:
    report = scan.report_of(finished_of(**records), hidden=True)
    written = []
    assert textview.print_report(report, written.append) == 0
    return written[0]


def test_w1_a_full_report_handed_to_a_hiding_view_prints_no_name():
    headphones = device("Robin's Headphones", "Bluetooth", "Error", 43)
    finished = finished_of(devices=ok([headphones]))
    full = scan.report_of(finished, hidden=False).shown()
    written = []
    code = textview.print_report(full, written.append)
    assert "Robin" not in "".join(written)
    assert code == 1
    with pytest.raises(NotSafeError):
        textview.render_report(full)


def test_w2_a_short_identity_path_in_a_disk_name_shows_nothing_of_it():
    name = win("D:", "Profile Trees", "Avery Quill", "notes.txt")
    text = hidden_text(disk=ok([disk(name, "Warning")]))
    for secret in ("Quill", "notes", "Avery", "Profile", "D:"):
        assert secret not in text
    assert "A disk is not healthy" in text


def test_w3_an_email_domain_in_a_disk_name_is_not_shown():
    name = win("D:", "Profiles", "Robin@westmere.example")
    text = hidden_text(disk=ok([disk(name, "Warning")]))
    for secret in ("westmere", "Robin", "@", "Profiles"):
        assert secret not in text


def test_w4_each_count_stays_with_its_own_service():
    records = (
        [service_failure("Backup PROFIL~1" + chr(92) + "logs", 5)] * 5
        + [service_failure("Windows Audio", 6)] * 4
        + [service_failure("Print/Spool", 7)] * 3
    )
    text = hidden_text(services=ok(records))
    assert "Windows Audio crashed 4 times" in text
    assert "2 other services crashed 8 times in all" in text
    for secret in ("Backup", "PROFIL", "logs", "Spool"):
        assert secret not in text


def _crash_text(app_value, system=None):
    # ``system`` is what the command says of the path's folder.
    record = {**app_crash(app_value), "system": system}
    result = crashes.evaluate(ok([record] * 6))
    return " ".join(i.title + " " + i.found for i in result.findings)


def test_d2_a_component_name_from_another_folder_is_an_ordinary_program():
    text = _crash_text(win("C:", "Demo", "svchost.exe"), False)
    assert "Windows component" not in text
    assert "The program svchost.exe keeps crashing" in text
    assert "Demo" not in text


def test_d2_a_component_in_the_system_folder_is_a_windows_component():
    text = _crash_text(win("C:", "Windows", "System32", "svchost.exe"), True)
    assert "The Windows component svchost.exe keeps crashing" in text
    assert "System32" not in text


def test_d2_with_no_path_the_class_comes_from_the_name():
    assert "Windows component svchost.exe" in _crash_text("svchost.exe")


@pytest.mark.parametrize(
    "letter, shown",
    [
        ("C", "Drive C:"),
        ("d", "Drive D:"),
        (" E", "A drive"),
        ("Ｃ", "A drive"),
        ("ı", "A drive"),  # dotless i: upper case is a plain "I"
    ],
)
def test_d6_a_drive_letter_is_checked_before_its_case_changes(letter, shown):
    record = volume(letter, size=1000, free=10)
    text = hidden_text(disk=ok([record]))
    assert shown in text
    assert "Ｃ" not in text


def test_d6_hiding_off_shows_the_letter_as_before():
    result = disk_memory.evaluate(ok([volume("d", 1000, 10)]))
    assert result.findings[0].title == "Drive D: is almost full"


SHARE = chr(92) * 2 + win("ROBIN-NAS", "private")


def hostile_checks():
    return test_scan.fake_checks(
        services=ok([service_failure("Robin's Sync Service")] * 9),
        devices=could_not_check(f"Access to {SHARE} is denied"),
    )


def test_d3_text_mode_shows_fixed_error_lines_and_no_names():
    out = io.StringIO()
    code = __main__.main(["--text"], out=out, checks=hostile_checks())
    assert code == 0
    printed = out.getvalue()
    assert "Robin" not in printed and "NAS" not in printed
    assert "Devices: Could not check." in printed


def test_d3_text_mode_with_hiding_off_still_shows_the_reason():
    out = io.StringIO()
    __main__.main(
        ["--text", "--show-identifying"], out=out, checks=hostile_checks()
    )
    assert "ROBIN-NAS" in out.getvalue()


def _window_texts(window):
    return " ".join(label.text() for label in window.findChildren(QLabel))


def test_d3_switching_hiding_on_leaves_no_full_name_in_the_window(qapp):
    checks = hostile_checks()
    finished = scan.Scan(checks, scan.collect_all(checks))
    window = app.MainWindow(h.Scanner(finished))
    try:
        window.switch.click()  # hiding off before the scan finishes
        window.start_scan()
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        assert "Robin" in _window_texts(window)
        window.switch.click()  # hiding back on
        h.pump(qapp)
        shown = _window_texts(window)
        assert "Robin" not in shown and "NAS" not in shown
    finally:
        window.close()
        h.pump(qapp)


def test_d3_a_scan_finishing_after_hiding_is_switched_on_shows_no_name(qapp):
    checks = hostile_checks()
    finished = scan.Scan(checks, scan.collect_all(checks))
    window = app.MainWindow(h.Scanner(finished))
    try:
        window.switch.click()
        window.start_scan()
        window.switch.click()  # on again while the scan runs
        assert h.wait_until(qapp, lambda: not window.is_scanning())
        h.pump(qapp)
        assert "Robin" not in _window_texts(window)
    finally:
        window.close()
        h.pump(qapp)


def test_the_service_sentence_reads_in_natural_order():
    records = [service_failure("Windows Audio", 19)] * 11
    (item,) = services.evaluate(ok(records)).findings
    assert item.found == (
        "Windows Audio crashed 11 times in the last 30 days, most recently "
        "on Nov 19, 2026."
    )
