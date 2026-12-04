"""The documents' promises about writing and about ending processes carry
their limits.

Two facts make a flat promise untrue: Windows PowerShell, which the program
starts to read, may update its own module cache in the user's profile; and
where Windows refuses the program a job object, the waits are the only guard
that ends every process. These tests fail when a document goes back to the
flat sentence, or when the one place that holds the detail loses it.
"""

import re

from test_documentation_paths import ROOT

README = (ROOT / "README.md").read_text(encoding="utf-8")
PRIVACY = (ROOT / "docs" / "PRIVACY.md").read_text(encoding="utf-8")
TODO = (ROOT / "TODO.md").read_text(encoding="utf-8")
HOW = (ROOT / "docs" / "HOW-IT-WORKS.md").read_text(encoding="utf-8")


def flat(text):
    return " ".join(text.split())


def test_privacy_holds_the_cache_detail_once():
    text = flat(PRIVACY)
    assert "## The PowerShell cache" in PRIVACY
    for needle in (
        "module analysis cache",
        "may update it whenever it runs",
        "does not write that file",
        "PSModuleAnalysisCachePath",
        "`NUL`",
        "about 2.7 seconds longer",
        "The program does not do it.",
    ):
        assert needle in text, needle
    assert PRIVACY.count("PSModuleAnalysisCachePath") == 1


def test_no_document_says_flatly_that_the_program_changes_or_stores_nothing():
    flat_claims = (
        r"\bIt changes nothing on the PC",
        r"\bIt stores nothing\b",
        r"\bNothing written during a scan",
        r"\b[Nn]othing is written anywhere",
    )
    for name, text in (
        ("README.md", README),
        ("docs/PRIVACY.md", PRIVACY),
        ("TODO.md", TODO),
        ("docs/HOW-IT-WORKS.md", HOW),
    ):
        for pattern in flat_claims:
            assert not re.search(pattern, flat(text)), (name, pattern)


def test_the_short_lines_point_at_the_cache_detail():
    assert "docs/PRIVACY.md#the-powershell-cache" in README
    assert "docs/PRIVACY.md#the-powershell-cache" in TODO
    assert "The program itself changes no setting and writes no file" in (
        flat(README)
    )


def test_the_limit_of_ending_every_process_is_stated_where_it_is_promised():
    text = flat(PRIVACY)
    for needle in (
        "the waits are the only guard",
        "could outlive the window",
        "job that forbids it",
    ):
        assert needle in text, needle
    assert "could outlive the window" in flat(README)
    assert "could outlive the window" in flat(TODO)
    assert not re.search(r"^- Nothing keeps running after", README, re.M)
