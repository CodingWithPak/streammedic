"""A built program in this checkout must be built from the current source.

The launcher starts the source when the build is out of date, but the
desktop shortcut starts the built program directly. So a merge without a
rebuild fails here. With no build in this checkout the test skips.
"""

import subprocess
import sys

import pytest

import build_program as bp
from test_start_route import ROOT, clean_env


def test_the_built_program_is_not_older_than_the_source():
    if not bp.built_program(ROOT).is_file():
        pytest.skip("there is no built program in this checkout")
    done = subprocess.run(
        [sys.executable, "-I", str(ROOT / "build_program.py"), "--check"],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if done.returncode == bp.CHECK_STALE:
        pytest.fail(bp.STALE_MESSAGE, pytrace=False)
    assert done.returncode == bp.CHECK_CURRENT, done.stdout + done.stderr
