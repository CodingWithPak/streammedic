"""The README says OBS is not checked while no check for it exists.

The name of the program promises more than this version does. The README
must keep saying so until the program's own list of checks holds a check
for OBS; the test reads that list, not a flag typed beside it.
"""

import re

from streammedic import scan
from test_documentation_paths import ROOT

README = (ROOT / "README.md").read_text(encoding="utf-8")
STREAMING_NAME = re.compile(r"\bobs\b|stream", re.IGNORECASE)


def flat(text):
    return " ".join(text.split())


def a_check_for_obs_exists():
    return any(STREAMING_NAME.search(check.name) for check in scan.CHECKS)


def test_the_readme_says_obs_is_not_in_this_version():
    if a_check_for_obs_exists():
        return
    text = flat(README)
    assert "A check for OBS" in text
    assert "is planned" in text
    assert "is not in this version" in text
    assert "does not yet check OBS or any streaming software" in text


def test_the_readme_does_not_claim_a_fix():
    text = flat(README).lower()
    assert "fixes" not in text and "repairs" not in text
