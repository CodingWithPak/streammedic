"""X4 (review round 6): a network path is not the Windows system folder."""

from __future__ import annotations

from identities import unc
from test_command_boundary import _crash_titles, pytestmark  # noqa: F401


def test_x4_a_component_run_from_a_share_is_an_ordinary_program():
    records, titles = _crash_titles(unc("fileserver", "apps", "svchost.exe"))
    assert [record["system"] for record in records] == [False] * 5
    assert "fileserver" not in str(records)
    assert titles == ["The program svchost.exe keeps crashing"]
