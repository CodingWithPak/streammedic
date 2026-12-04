"""Class check: the hiding choice has one owner, set once per view.

Hiding is applied at two stages: before the rules run, device records
are cut down to maker and kind, and when a view is built, the findings
that name things are dropped. The choice used to be given to each stage
separately, under several names, so the two could disagree; hiding off
then showed no device names. Now a report is built from one value,
``hidden``, which it keeps, and a view reads it from the report instead
of taking a second one.
"""

from __future__ import annotations

import inspect

import pytest
import test_scan
from builders import device, ok

from streammedic import scan, textview
from streammedic.model import Report
from streammedic.window.findings import CheckList

NAME = "Robin's Headphones"

# Every name the choice has gone by.
CHOICE_NAMES = {
    "hidden",
    "named",
    "show_identifying",
    "stream_safe",
    "hide_device_names",
}


def _finished() -> scan.Scan:
    records = [device(NAME, "Bluetooth", "Error", None)]
    checks = test_scan.fake_checks(devices=ok(records))
    return scan.Scan(checks, scan.collect_all(checks))


def _choice_parameters(function) -> set[str]:
    return set(inspect.signature(function).parameters) & CHOICE_NAMES


@pytest.mark.parametrize("hidden", [True, False])
def test_one_value_sets_both_stages(hidden):
    report = scan.report_of(_finished(), hidden)
    text = textview.render_report(report)
    assert (NAME in text) is not hidden, "the two stages disagree"
    assert ("Bluetooth device" in text) is hidden


def test_no_view_takes_a_second_value():
    for function in (
        Report.shown,
        textview.render_report,
        textview.print_report,
        CheckList.fill,
    ):
        assert _choice_parameters(function) == set(), function.__qualname__


def test_every_builder_takes_the_choice_once_under_one_name():
    for function in (scan.build_report, scan.run, scan.report_of):
        assert _choice_parameters(function) == {"hidden"}, function.__name__
        default = inspect.signature(function).parameters["hidden"].default
        assert default is True, function.__name__


def test_text_mode_builds_its_report_with_report_of(monkeypatch):
    asked = []
    real = scan.report_of

    def spy(finished, hidden=True, show_all=False):
        asked.append(hidden)
        return real(finished, hidden, show_all=show_all)

    monkeypatch.setattr(scan, "report_of", spy)
    for hidden in (True, False):
        textview.run(hidden, [].append, checks=test_scan.fake_checks())
    assert asked == [True, False]
