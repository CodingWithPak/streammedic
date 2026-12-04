"""Plain-text output: contents, stream-safe, control characters."""

import dataclasses
import re

from identities import win

from streammedic import textview, verdict
from streammedic.model import (
    HIDDEN_REASON,
    CheckResult,
    Finding,
    Light,
    Report,
    Severity,
)

HOME = win("C:", "Users", "samsm")
ESC = chr(27)
BEL = chr(7)


def finding(title="Thing is wrong", found="It broke.", means="Bad.", do=None):
    steps = ("Restart.", "Call someone.") if do is None else do
    return Finding(Severity.BAD, title, found, means, steps)


def sample_report(hidden=True):
    return Report(
        (
            CheckResult.from_findings("Services", [finding()], "unused"),
            CheckResult.from_findings("Crashes", [], "No crashes found."),
            CheckResult.could_not_check("Devices", "No access."),
            CheckResult.from_findings("Disk", [], "Disks are fine."),
        ),
        hidden,
    )


def identifying_report(hidden=True):
    """A report whose full texts and reason hold the invented person.

    Like a rule's finding, the finding's own text is the tool's words,
    and the finding with the names is kept in ``named``.
    """
    text = f"sam on EXAMPLE-PC opened {HOME}\\file"
    named = finding(title=text, found=text, means=text, do=(text,))
    own = dataclasses.replace(finding(), named=(named,))
    return Report(
        (
            CheckResult.from_findings("Services", [own], ""),
            CheckResult.could_not_check("Devices", text),
            CheckResult.from_findings("Disk", [], "Disks are fine."),
        ),
        hidden,
    )


def test_verdict_line_names_the_light_the_sentence_and_the_count():
    lines = textview.render_report(sample_report()).splitlines()
    assert lines[0] == (
        "Verdict: Red. One thing needs attention. 3 of 4 checks ran."
    )


def test_review_12_four_failed_checks_light_nothing():
    report = Report(
        tuple(
            CheckResult.could_not_check(name, "Refused.")
            for name in ("Crashes", "Services", "Devices", "Disk")
        )
    )
    lines = textview.render_report(report).splitlines()
    assert lines[0] == (
        "Verdict: no light. Nothing could be checked. 0 of 4 checks ran."
    )
    assert "Green" not in lines[0]


def test_both_views_take_their_words_from_one_place():
    for report in (sample_report(), Report(())):
        words = verdict.of_report(report)
        first = textview.render_report(report).splitlines()[0]
        assert words.sentence in first and words.line in first
        assert verdict.light_word(words.lamp) in first


def test_light_words():
    assert verdict.light_word(Light.GREEN) == "Green"
    assert verdict.light_word(Light.YELLOW) == "Yellow"
    assert verdict.light_word(Light.RED) == "Red"
    assert verdict.light_word(None) == "no light"


def test_finding_shows_title_found_means_and_numbered_steps():
    text = textview.render_report(sample_report())
    assert "Thing is wrong" in text
    assert "Found: It broke." in text
    assert "Means: Bad." in text
    assert "1. Restart." in text and "2. Call someone." in text


def test_all_good_and_could_not_check_lines():
    text = textview.render_report(sample_report(hidden=False))
    assert "Crashes: No crashes found." in text
    assert "Devices: Could not check. No access." in text
    hidden = textview.render_report(sample_report())
    assert "Devices: Could not check. " + HIDDEN_REASON in hidden


def test_stream_safe_output_has_no_identifying_text():
    text = textview.render_report(identifying_report())
    assert not re.search(r"(?i)\bsam\b|samsm|EXAMPLE-PC", text)


def test_show_identifying_keeps_it():
    text = textview.render_report(identifying_report(hidden=False))
    assert "EXAMPLE-PC" in text and "samsm" in text


def test_control_characters_never_reach_the_output():
    nasty = f"a{ESC}[2Jb{BEL}c\x00d\x9be\r\nf g‮h"
    report = Report(
        (
            CheckResult.from_findings(
                nasty, [finding(nasty, nasty, nasty, (nasty,))], nasty
            ),
            CheckResult.could_not_check(nasty, nasty),
            CheckResult.from_findings(nasty, [], nasty),
        )
    )
    for hidden in (True, False):
        text = textview.render_report(
            dataclasses.replace(report, hidden=hidden)
        )
        bad = [c for c in text if c != "\n" and not c.isprintable()]
        assert bad == [], hidden
        assert ESC not in text and BEL not in text
        assert "a?[2Jb" in text


def test_sanitize_keeps_ordinary_text_including_accents():
    assert textview.sanitize("Café — ok") == "Café — ok"


def test_sanitize_turns_line_breaks_into_spaces():
    assert textview.sanitize("a\nb\tc") == "a b c"


def test_a_hiding_failure_shows_nothing_identifying(monkeypatch):
    def broken(report):
        raise RuntimeError("EXAMPLE-PC")

    monkeypatch.setattr(textview, "_render", broken)
    out = []
    code = textview.print_report(identifying_report(), out.append)
    assert code == 1
    assert "EXAMPLE-PC" not in "".join(out) and "samsm" not in "".join(out)


def broken_render(monkeypatch):
    def broken(report):
        raise RuntimeError("EXAMPLE-PC")

    monkeypatch.setattr(textview, "_render", broken)


def test_a_failure_with_hiding_off_does_not_claim_hiding_failed(monkeypatch):
    broken_render(monkeypatch)
    out = []
    code = textview.print_report(identifying_report(hidden=False), out.append)
    text = "".join(out)
    assert code == 1
    assert text == f"{verdict.FAILED} {verdict.FAILED_LINE}\n"
    assert "hidden" not in text and "--show-identifying" not in text


def test_a_failure_with_hiding_on_keeps_the_hiding_sentence(monkeypatch):
    broken_render(monkeypatch)
    out = []
    textview.print_report(identifying_report(hidden=True), out.append)
    assert "".join(out) == (
        "Personal details could not be hidden, so nothing is shown. "
        "Run again, or use --show-identifying on a private screen.\n"
    )
