"""The command line: usage, --text, --show-identifying."""

import io
import subprocess
import sys

import pytest
import test_scan
from builders import device, ok

from pchealth import __main__ as entry
from pchealth import scan


def run(argv, checks=None, window=None):
    out = io.StringIO()
    code = entry.main(argv, out, checks=checks, window=window)
    return code, out.getvalue()


def boom_checks():
    def boom(runner):
        raise AssertionError("a scan must not start")

    return test_scan.fake_checks(crashes=boom)


def test_no_option_opens_the_window_and_does_not_scan_or_print():
    opened = []
    code, text = run([], boom_checks(), window=lambda: opened.append(1) or 7)
    assert opened == [1]
    assert code == 7 and text == ""


def test_help_prints_usage_and_opens_nothing():
    def never():
        raise AssertionError("no window for --help")

    for option in ("--help", "-h"):
        code, text = run([option], boom_checks(), window=never)
        assert code == 0 and "usage" in text.lower() and "--text" in text


def test_show_identifying_alone_prints_usage_and_opens_nothing():
    def never():
        raise AssertionError("no window")

    code, text = run(["--show-identifying"], boom_checks(), window=never)
    assert code == 0 and "usage" in text.lower()


def test_text_mode_never_opens_the_window():
    def never():
        raise AssertionError("no window in text mode")

    code, _ = run(["--text"], test_scan.fake_checks(), window=never)
    assert code == 0


def test_text_mode_does_not_load_the_window_toolkit():
    probe = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import sys, pchealth.__main__;" "print('PySide6' in sys.modules)",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert probe.stdout.strip() == "False", probe.stderr


def test_text_runs_a_scan_and_exits_zero_whatever_the_light():
    bad = [device("Example Part", "Net", "Error", "CM_PROB_FAILED_ADD")]
    code, text = run(["--text"], test_scan.fake_checks(devices=ok(bad)))
    assert code == 0
    assert text.startswith(
        "Verdict: Yellow. One thing needs attention. 4 of 4 checks ran."
    )


def test_text_is_stream_safe_by_default():
    named = [device("Robin's Headphones", "Bluetooth", "Error", None)]
    checks = test_scan.fake_checks(devices=ok(named))
    _, safe = run(["--text"], checks)
    _, shown = run(["--text", "--show-identifying"], checks)
    assert "Robin" not in safe and "Bluetooth device" in safe
    assert "Robin's Headphones" in shown


def test_unknown_option_exits_with_an_error():
    with pytest.raises(SystemExit) as stop:
        run(["--nope"])
    assert stop.value.code != 0


def test_interrupt_cancels_and_exits_130(monkeypatch):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(scan, "collect_all", interrupted)
    code, text = run(["--text"], test_scan.fake_checks())
    assert code == 130 and "cancel" in text.lower()
