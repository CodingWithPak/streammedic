"""Kinds of program: Windows part, tool run by others, or application."""

import pytest

from streammedic import programkind
from streammedic.programkind import Kind, kind_of


@pytest.mark.parametrize(
    "name",
    [
        "svchost.exe",
        "explorer.exe",
        "dwm.exe",
        "csrss.exe",
        "lsass.exe",
        "winlogon.exe",
        "services.exe",
        "RuntimeBroker.exe",
        "SEARCHHOST.EXE",
    ],
)
def test_windows_components(name):
    assert kind_of(name) is Kind.WINDOWS


@pytest.mark.parametrize(
    "name",
    [
        "python.exe",
        "pythonw.exe",
        "python3.12.exe",
        "py.exe",
        "node.exe",
        "ffmpeg.exe",
        "git.exe",
        "powershell.exe",
        "pwsh.exe",
        "cmd.exe",
        "java.exe",
        "javaw.exe",
        "Python.EXE",
    ],
)
def test_tools_run_by_other_programs(name):
    assert kind_of(name) is Kind.TOOL


@pytest.mark.parametrize(
    "name",
    ["example.exe", "alpha.exe", "pythonista.exe", "gitkraken.exe", "", "x"],
)
def test_everything_else_is_an_application(name):
    assert kind_of(name) is Kind.APPLICATION


def test_ascii_case_does_not_matter_and_spaces_are_the_collectors_job():
    assert kind_of("SvcHost.exe") is Kind.WINDOWS
    # Rules never trim: the collector already did.
    assert kind_of(" svchost.exe") is Kind.APPLICATION


def test_a_name_in_both_lists_would_be_a_mistake():
    assert not programkind.WINDOWS_COMPONENTS & programkind.TOOLS


def test_the_lists_are_lower_case_file_names():
    for name in programkind.WINDOWS_COMPONENTS | programkind.TOOLS:
        assert name == name.lower() and name.endswith(".exe")


@pytest.mark.parametrize(
    "name,expected",
    [
        ("svchost.exe", Kind.WINDOWS),
        ("cmd.exe", Kind.TOOL),
        ("zqhelper.exe", Kind.WINDOWS_FOLDER),
        ("chrome.exe", Kind.WINDOWS_FOLDER),
        ("", Kind.WINDOWS_FOLDER),
    ],
)
def test_only_a_listed_component_in_a_windows_folder_is_part_of_windows(
    name, expected
):
    # Review R3-6: the folder shows where a program ran, not who made it.
    assert programkind.kind_by_place(name, True) is expected


def test_outside_windows_folders_the_name_alone_decides():
    assert programkind.kind_by_place("zqhelper.exe", False) is Kind.APPLICATION
    assert programkind.kind_by_place("zqhelper.exe", None) is Kind.APPLICATION
