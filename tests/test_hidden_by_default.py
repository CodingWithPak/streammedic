"""Every rendering function hides names unless told otherwise."""

from __future__ import annotations

import inspect

from builders import ok, service_failure

from streammedic import scan, textview
from streammedic.model import CheckResult, Report
from streammedic.rules import services

INVENTED = "Tamsin Courier"


def test_the_one_argument_render_hides_names():
    records = [service_failure(INVENTED, day) for day in (10, 11, 12)]
    text = textview.render_report(Report((services.evaluate(ok(records)),)))
    assert "A service keeps crashing" in text
    assert INVENTED not in text


def _default(function, name):
    return inspect.signature(function).parameters[name].default


def test_no_function_has_a_default_that_shows_names():
    empty = inspect.Parameter.empty
    for function in (
        textview.run,
        CheckResult.shown,
        scan.build_report,
        scan.run,
        scan.report_of,
    ):
        assert _default(function, "hidden") in (empty, True)
    assert Report(()).hidden is True
