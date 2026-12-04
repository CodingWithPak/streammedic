"""The words of the verdict."""

import pytest
import windowhelpers as h

from streammedic import scan
from streammedic.model import Light, Report, Severity
from streammedic import verdict


def report(*results):
    return scan.report_of(h.scan_of(results), hidden=False)


def test_healthy_when_every_check_ran_and_found_nothing():
    words = verdict.of_report(report(*[h.result(n) for n in h.NAMES]))
    assert words.sentence == "This PC looks healthy."
    assert words.line == "4 of 4 checks ran."
    assert words.lamp is Light.GREEN


def test_nothing_checked_lights_no_lamp():
    words = verdict.of_report(
        report(*[h.result(n, reason="no") for n in h.NAMES])
    )
    assert words.sentence == "Nothing could be checked."
    assert words.lamp is None


def test_a_partly_checked_clean_pc_is_not_called_healthy():
    words = verdict.of_report(
        report(h.result("A"), h.result("B", reason="no"))
    )
    assert words.sentence != verdict.HEALTHY
    assert words.line == "1 of 2 checks ran."


@pytest.mark.parametrize(
    ("count", "sentence"),
    [
        (1, "One thing needs attention."),
        (2, "Two things need attention."),
        (10, "Ten things need attention."),
        (11, "11 things need attention."),
    ],
)
def test_the_count_is_in_words_for_small_numbers(count, sentence):
    findings = [h.finding(f"Part {i}", Severity.WARN) for i in range(count)]
    words = verdict.of_report(report(h.result("A", *findings)))
    assert words.sentence == sentence
    assert words.lamp is Light.YELLOW


def test_one_bad_finding_makes_the_light_red():
    bad = h.finding("Part", Severity.BAD)
    words = verdict.of_report(report(h.result("A", bad)))
    assert words.lamp is Light.RED


def test_the_state_is_always_carried_by_words():
    for built in (
        report(h.result("A")),
        report(h.result("A", h.finding())),
        report(h.result("A", reason="no")),
    ):
        assert verdict.of_report(built).sentence.endswith(".")


def test_report_type_is_the_models():
    assert isinstance(report(h.result("A")), Report)
