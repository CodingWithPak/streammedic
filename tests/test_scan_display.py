"""scan_pc and report_of: one scan, shown with or without hiding."""

import pytest
import test_scan
from builders import device, ok, service_failure


from streammedic import scan
from streammedic.model import Light, Report


def test_scan_pc_asks_windows_once():
    calls = []

    def counting(runner):
        calls.append(1)
        return ok([])

    finished = scan.scan_pc(test_scan.fake_checks(crashes=counting))
    assert calls == [1]
    assert len(finished.answers) == 4 and len(finished.checks) == 4
    scan.report_of(finished, True)
    scan.report_of(finished, False)
    assert calls == [1]  # showing again never asks again


def test_report_of_names_an_unlisted_service_only_when_shown():
    named = [service_failure("sam-sync", day=d) for d in range(1, 6)]
    checks = test_scan.fake_checks(services=ok(named))
    finished = scan.Scan(checks, scan.collect_all(checks))
    hidden = scan.report_of(finished, hidden=True).shown()
    shown = scan.report_of(finished, hidden=False).shown()
    assert "sam" not in hidden.results[1].findings[0].title
    assert "sam-sync" in shown.results[1].findings[0].title


def test_report_of_shows_device_kinds_only_when_stream_safe():
    named = [device("Robin's Headphones", "Bluetooth", "Error", None)]
    checks = test_scan.fake_checks(devices=ok(named))
    finished = scan.Scan(checks, scan.collect_all(checks))
    safe = scan.report_of(finished, True).shown()
    plain = scan.report_of(finished, False).shown()
    safe = safe.results[2].findings[0].title
    plain = plain.results[2].findings[0].title
    assert "Robin" not in safe and "Bluetooth device" in safe
    assert "Robin" in plain


def test_report_of_is_a_report_and_stream_safe_by_default():
    finished = scan.scan_pc(test_scan.fake_checks())
    report = scan.report_of(finished)
    assert isinstance(report, Report) and report.light is Light.GREEN


def test_if_hiding_fails_the_conversion_raises_instead_of_returning_text(
    monkeypatch,
):
    def broken(self):
        raise RuntimeError("no")

    monkeypatch.setattr(Report, "shown", broken)
    finished = scan.scan_pc(test_scan.fake_checks())
    with pytest.raises(RuntimeError):
        scan.report_of(finished, True).shown()
