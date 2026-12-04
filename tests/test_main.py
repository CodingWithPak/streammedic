"""The command line: usage, --text, --show-identifying."""

import io
import subprocess
import sys

import pytest
import test_scan
from builders import device, ok

from streammedic import __main__ as entry
from streammedic import scan


def run(argv, checks=None, window=None):
    out = io.StringIO()
    code = entry.main(argv, out, checks=checks, window=window)
    return code, out.getvalue()


@pytest.fixture
def scan_calls(monkeypatch):
    """The calls made to the scan's entry points; a test expects none.

    A collector that raises is not enough to show that no scan started:
    the scan worker catches the error, so a scan that ran and then
    returned would still pass. The entry points themselves record each
    call (and raise, so the test stops there).
    """
    calls = []

    def spy(name):
        def called(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"{name} must not be called")

        return called

    monkeypatch.setattr(entry.textview, "run", spy("textview.run"))
    monkeypatch.setattr(scan, "scan_pc", spy("scan.scan_pc"))
    monkeypatch.setattr(scan, "collect_all", spy("scan.collect_all"))
    return calls


def test_no_option_opens_the_window_and_does_not_scan_or_print(scan_calls):
    opened = []
    checks = test_scan.fake_checks()
    code, text = run([], checks, window=lambda: opened.append(1) or 7)
    assert opened == [1]
    assert code == 7 and text == ""
    assert scan_calls == []


def test_help_prints_usage_and_opens_nothing(scan_calls):
    def never():
        raise AssertionError("no window for --help")

    for option in ("--help", "-h"):
        code, text = run([option], test_scan.fake_checks(), window=never)
        assert code == 0 and "usage" in text.lower() and "--text" in text
    assert scan_calls == []


def test_show_identifying_alone_prints_usage_and_opens_nothing(scan_calls):
    def never():
        raise AssertionError("no window")

    checks = test_scan.fake_checks()
    code, text = run(["--show-identifying"], checks, window=never)
    assert code == 0 and "usage" in text.lower()
    assert scan_calls == []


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
            "import sys, streammedic.__main__;"
            "print('PySide6' in sys.modules)",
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


# --- no output stream ----------------------------------------------------
# The built program is windowed. Started from a terminal with no
# redirection, Python gives it no standard output or error: both are None.


def test_text_with_no_standard_output_exits_without_scanning(
    monkeypatch, scan_calls
):
    monkeypatch.setattr(sys, "stdout", None)
    for argv in (["--text"], ["--help"], ["--show-all"]):
        code = entry.main(argv, checks=test_scan.fake_checks())
        assert code == entry.NO_OUTPUT_EXIT, argv
    assert scan_calls == []


def test_the_window_still_opens_with_no_standard_output(
    monkeypatch, scan_calls
):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    checks = test_scan.fake_checks()
    assert entry.main([], checks=checks, window=lambda: 0) == 0
    assert scan_calls == []


def test_text_works_as_before_with_no_standard_error(monkeypatch):
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", None)
    assert entry.main(["--text"], checks=test_scan.fake_checks()) == 0
    assert "4 of 4 checks ran" in out.getvalue()


def test_an_unknown_option_with_no_streams_exits_with_the_usage_code(
    monkeypatch,
):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(SystemExit) as stop:
        entry.main(["--nope"])
    assert stop.value.code == 2


def test_the_no_output_code_is_none_of_the_other_exit_codes():
    assert entry.NO_OUTPUT_EXIT not in (0, 1, 2, 130)
