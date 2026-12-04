"""The release tag check: only ``v`` plus the exact version passes."""

import os
import subprocess
import sys

import pytest

import release_tag as rt
from test_start_route import ROOT


def test_a_matching_tag_passes():
    assert rt.release_tag_matches("v1.2.3", "1.2.3")
    assert rt.release_tag_problem("v1.2.3", "1.2.3") is None


def test_a_different_number_names_both_values():
    sentence = rt.release_tag_problem("v1.2.4", "1.2.3")
    assert "v1.2.4" in sentence and "1.2.3" in sentence
    assert not rt.release_tag_matches("v1.2.4", "1.2.3")


@pytest.mark.parametrize(
    "tag",
    [
        "v1.2.3-rc1",
        "v1.2.3 ",
        " v1.2.3",
        "v1.2.3\n",
        "v1.2.3.4",
        "v1.2",
        "1.2.3",
        "V1.2.3",
        "vv1.2.3",
        "v1.2.3extra",
        "refs/tags/v1.2.3",
        "v1.02.3",
        "v\uff11.2.3",
    ],
)
def test_a_tag_with_extra_text_or_another_form_fails(tag):
    assert not rt.release_tag_matches(tag, "1.2.3")
    assert rt.release_tag_problem(tag, "1.2.3")


def test_an_empty_tag_fails_with_a_sentence():
    sentence = rt.release_tag_problem("", "1.2.3")
    assert "v1.2.3" in sentence


@pytest.mark.parametrize(
    "tag",
    [
        "v1.2.3; echo hi",
        "v1.2.3 && calc",
        "v1.2.3 | more",
        "`id`",
        "$(id)",
        "v1.2.3\n::error::injected",
        "v1.2.3\x1b[31m",
        '"; rm -rf /; "',
        "%PATH%",
    ],
)
def test_a_tag_with_shell_characters_fails_and_is_printed_safely(tag):
    sentence = rt.release_tag_problem(tag, "1.2.3")
    assert sentence
    assert "\n" not in sentence
    assert "\x1b" not in sentence


def test_a_very_long_tag_is_shortened_in_the_sentence():
    sentence = rt.release_tag_problem("v" + "9" * 5000, "1.2.3")
    assert len(sentence) < 400


@pytest.mark.parametrize("version", ["", "1.2", "1.2.3rc1", "1.2.3.4", "x"])
def test_a_version_that_is_not_three_numbers_never_matches(version):
    assert not rt.release_tag_matches(f"v{version}", version)


def run_module(*args, **env):
    full = dict(os.environ)
    full.pop("PYTHONPATH", None)
    full.update(env)
    return subprocess.run(
        [sys.executable, "-m", "release_tag", *args],
        cwd=ROOT,
        env=full,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_the_command_exits_zero_for_the_project_version():
    version = rt.project_version()
    done = run_module(f"v{version}")
    assert done.returncode == 0, done.stdout


def test_the_command_exits_one_for_a_wrong_tag():
    done = run_module("v999.0.0")
    assert done.returncode == 1
    assert "v999.0.0" in done.stdout


def test_the_command_exits_one_for_no_tag_or_two():
    assert run_module().returncode == 1
    assert run_module("v0.0.0", "v0.0.0").returncode == 1


def test_a_tag_with_shell_characters_given_to_the_command_is_just_text():
    done = run_module("v1.0.0; echo hi")
    assert done.returncode == 1
    assert done.stdout.startswith("The tag 'v1.0.0; echo hi' is not")
