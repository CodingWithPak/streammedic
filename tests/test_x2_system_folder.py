"""X2 (review round 6): PowerShell is found from Windows, not the env."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from identities import unc, win

from streammedic import powershell

API_FOLDER = win("C:", "Example", "Windows", "System32")


def test_x2_a_linked_system_root_is_never_touched(monkeypatch):
    # The reviewer's case: SystemRoot names a local folder that is a link
    # to a share. Nothing taken from the environment may reach the disk.
    monkeypatch.setenv("SystemRoot", win("C:", "WindowsLink"))
    monkeypatch.setenv("windir", unc("fileserver", "Windows"))
    monkeypatch.setattr(powershell, "system_folder", lambda: API_FOLDER)
    touched = []
    monkeypatch.setattr(
        Path, "is_file", lambda self: touched.append(str(self)) or True
    )
    calls = []

    def runner(args, timeout, env=None):
        calls.append(args)
        return powershell.ProcessOutput(0, b"[]", False)

    utility = ("Microsoft.PowerShell.Utility",)
    assert powershell.run_json(
        "Get-Date", 5, runner=runner, modules=utility
    ).ok
    expected = win(API_FOLDER, "WindowsPowerShell", "v1.0", "powershell.exe")
    assert touched == [expected]
    assert calls[0][0] == expected


def test_x2_no_system_folder_means_no_executable(monkeypatch):
    monkeypatch.setenv("SystemRoot", win("C:", "Windows"))
    monkeypatch.setattr(powershell, "system_folder", lambda: None)
    assert powershell.powershell_path() is None


def test_x2_a_system_folder_that_is_not_a_drive_path_is_refused(monkeypatch):
    monkeypatch.setattr(
        powershell, "system_folder", lambda: unc("fileserver", "System32")
    )
    assert powershell.powershell_path() is None


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_x2_windows_gives_a_local_system_folder():
    folder = powershell.windows_system_folder()
    assert folder is not None
    assert re.match(r"^[A-Za-z]:\\", folder)
    assert folder.lower().endswith("system32")
