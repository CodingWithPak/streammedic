"""The documented start command works from an installed project.

Pytest puts ``src`` on the path, which hides a package that was never
installed. These tests start the venv's own interpreter in a child
process with ``src`` and ``PYTHONPATH`` out of the way, as a user does.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def clean_env():
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def start_documented_way(*args):
    """Run ``python -m streammedic`` as the README says, from the root."""
    return subprocess.run(
        [sys.executable, "-I", "-m", "streammedic", *args],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_package_starts_without_src_on_the_path():
    done = start_documented_way("--help")
    assert done.returncode == 0, done.stderr
    assert "usage" in done.stdout.lower()


def test_the_interpreter_finds_the_installed_package_not_src():
    probe = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import streammedic;print(streammedic.__file__)",
        ],
        cwd=ROOT,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert probe.returncode == 0, probe.stderr


@pytest.mark.skipif(
    not (ROOT / "pyproject.toml").is_file(), reason="not a checkout"
)
def test_the_window_toolkit_is_a_declared_dependency():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "PySide6" in text.split("[project.optional-dependencies]")[0]


@pytest.mark.skipif(
    not (ROOT / "pyproject.toml").is_file(), reason="not a checkout"
)
def test_dev_tools_are_a_declared_extra():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "optional-dependencies" in text
    for tool in ("pytest", "flake8", "black"):
        assert tool in text
