"""scan.run with fake collectors: healthy, answer key, failures, cancel."""

import dataclasses
import threading
import time

from builders import device, ok, service_failure
from test_powershell_cancel import (
    CANCEL_SECONDS,
    SLEEPER,
    SLOW_START,
    measured,
    record_children,
    set_after,
    slow_children,
)

from streammedic import scan
from streammedic.model import Light, Status
from streammedic.powershell import could_not_check
from streammedic.rules import crashes, devices, disk_memory, services

# The keyword each real check goes by in ``fake_checks``. A check this
# table does not know goes by its own name, with no records.
RECORD_KEY = {
    crashes.NAME: "crashes",
    services.NAME: "services",
    devices.NAME: "devices",
    disk_memory.NAME: "disk",
}


def fake_checks(**records):
    """Every check in ``scan.CHECKS``, each with a fake collector."""

    def pick(key):
        value = records.get(key, ok([]))
        if callable(value):
            return value
        return lambda runner: value

    return tuple(
        dataclasses.replace(
            check, collect=pick(RECORD_KEY.get(check.name, check.name))
        )
        for check in scan.CHECKS
    )


def by_name(report):
    return {result.name: result for result in report.results}


def test_all_healthy_is_green_with_four_checks_run():
    report = scan.run(fake_checks())
    assert report.light is Light.GREEN
    total = len(scan.CHECKS)
    assert report.checks_ran == total and report.checks_total == total
    assert [r.name for r in report.results] == [c.name for c in scan.CHECKS]
    assert all(r.status is Status.OK for r in report.results)


def test_answer_key_records_give_audio_and_bluetooth_findings():
    audio = [service_failure("Windows Audio", day=d) for d in range(2, 13)]
    adapter = [
        device(
            "Example Bluetooth Adapter", "Net", "Error", "CM_PROB_FAILED_ADD"
        )
    ]
    report = scan.run(
        fake_checks(services=ok(audio), devices=ok(adapter)), hidden=False
    )
    results = by_name(report.shown())
    assert report.light is Light.RED
    assert "Windows Audio" in results[services.NAME].findings[0].title
    title = results[devices.NAME].findings[0].title
    assert "Example Bluetooth Adapter" in title


def test_one_collector_raising_leaves_the_others_running():
    def boom(runner):
        raise RuntimeError("secret detail")

    started = time.monotonic()
    report = scan.run(fake_checks(crashes=boom))
    assert time.monotonic() - started < 3
    results = by_name(report)
    assert results[crashes.NAME].status is Status.COULD_NOT_CHECK
    assert "secret detail" not in results[crashes.NAME].reason
    assert results[crashes.NAME].reason
    assert report.checks_ran == 3
    assert results[services.NAME].status is Status.OK


def test_one_collector_saying_could_not_check_is_shown_with_its_reason():
    report = scan.run(fake_checks(disk=could_not_check("no access")))
    result = by_name(report)[disk_memory.NAME]
    assert result.status is Status.COULD_NOT_CHECK
    assert result.reason == "no access"
    assert report.checks_ran == 3


def test_a_collector_returning_nonsense_is_could_not_check():
    report = scan.run(fake_checks(crashes=lambda runner: "not a result"))
    assert by_name(report)[crashes.NAME].status is Status.COULD_NOT_CHECK


def test_a_rule_that_raises_is_could_not_check():
    def bad_rule(collected):
        raise ValueError("secret detail")

    check = scan.Check("Odd", lambda runner: ok([]), bad_rule)
    report = scan.run((check,))
    (result,) = report.results
    assert result.status is Status.COULD_NOT_CHECK
    assert "secret detail" not in result.reason


def test_a_collector_that_overruns_its_time_is_could_not_check():
    release = threading.Event()

    def slow(runner):
        release.wait(10)
        return ok([])

    started = time.monotonic()
    report = scan.run(fake_checks(crashes=slow), check_seconds=0.3)
    release.set()
    assert time.monotonic() - started < 3
    result = by_name(report)[crashes.NAME]
    assert result.status is Status.COULD_NOT_CHECK
    assert "long" in result.reason
    assert report.checks_ran == 3


def test_cancel_set_before_the_start_starts_no_collector():
    cancel = threading.Event()
    cancel.set()
    called = []

    def spy(runner):
        called.append(1)
        return ok([])

    report = scan.run(fake_checks(crashes=spy), cancel=cancel)
    assert called == []
    assert report.checks_ran == 0
    assert all("cancel" in r.reason.lower() for r in report.results)


def test_cancel_during_a_slow_collector_returns_fast_and_ends_the_child(
    monkeypatch, record_property
):
    children = record_children(monkeypatch)
    cancel = threading.Event()

    def slow(runner):
        out = runner(SLEEPER, 60)
        assert out.cancelled
        return could_not_check("cancelled inside")

    cancelled_at = set_after(0.4, cancel)
    started = time.monotonic()
    report = scan.run(fake_checks(crashes=slow), cancel=cancel)
    after, times = measured(started, cancelled_at, record_property)
    assert after < CANCEL_SECONDS, times
    assert report.checks_ran == 0
    assert len(children) == 1 and children[0].poll() is not None


def test_cancel_during_a_collector_that_ignores_the_runner(record_property):
    cancel = threading.Event()
    release = threading.Event()

    def stubborn(runner):
        release.wait(10)
        return ok([])

    cancelled_at = set_after(0.3, cancel)
    started = time.monotonic()
    report = scan.run(fake_checks(crashes=stubborn), cancel=cancel)
    after, times = measured(started, cancelled_at, record_property)
    release.set()
    # The collector holds on for 10 s; the scan must not wait for it.
    assert after < CANCEL_SECONDS, times
    assert by_name(report)[crashes.NAME].status is Status.COULD_NOT_CHECK


def test_an_interrupt_still_ends_the_child(monkeypatch):
    children = record_children(monkeypatch)

    class Interrupt(BaseException):
        pass

    started = threading.Event()

    def slow(runner):
        started.set()
        runner(SLEEPER, 60)
        return ok([])

    real_wait = threading.Event.wait

    def wait(self, timeout=None):
        if threading.current_thread() is threading.main_thread() and children:
            raise Interrupt
        return real_wait(self, timeout)

    monkeypatch.setattr(threading.Event, "wait", wait)
    try:
        scan.run(fake_checks(crashes=slow))
    except Interrupt:
        pass
    monkeypatch.undo()
    assert children and all(c.poll() is not None for c in children)


def test_hide_device_names_applies_only_when_asked():
    records = [device("Robin's Headphones", "Bluetooth", "Error", None)]
    checks = fake_checks(devices=ok(records))
    shown = scan.run(checks, hidden=False).shown().results[2]
    hidden = scan.run(checks, hidden=True).results[2]
    assert "Robin's Headphones" in shown.findings[0].title
    assert "Robin" not in hidden.findings[0].title
    assert "Bluetooth device" in hidden.findings[0].title
    # With the names hidden at the source, not even the named findings
    # hold them.
    assert hidden.findings[0].named == ()


def test_collect_then_build_lets_one_scan_make_both_reports():
    records = [device("Robin's Headphones", "Bluetooth", "Error", None)]
    checks = fake_checks(devices=ok(records))
    collected = scan.collect_all(checks)
    plain = scan.build_report(checks, collected, hidden=False).shown()
    safe = scan.build_report(checks, collected, hidden=True)
    assert "Robin" in plain.results[2].findings[0].title
    assert "Robin" not in safe.results[2].findings[0].title


def test_real_checks_are_the_four_collectors_in_order():
    names = [check.name for check in scan.CHECKS]
    assert names == [
        crashes.NAME,
        services.NAME,
        devices.NAME,
        disk_memory.NAME,
    ]


def test_review_7_cancel_while_a_child_is_created_still_ends_it(monkeypatch):
    made = slow_children(monkeypatch)
    cancel = threading.Event()

    def slow(runner):
        runner(SLEEPER, 60)
        return ok([])

    threading.Timer(0.2, cancel.set).start()
    started = time.monotonic()
    report = scan.run(fake_checks(crashes=slow), cancel=cancel)
    # The scan keeps the child until it is confirmed ended.
    assert len(made) == 1 and made[0].poll() is not None
    assert time.monotonic() - started < SLOW_START + 3
    assert report.checks_ran == 0
