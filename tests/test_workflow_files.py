"""The workflow files under .github/workflows are safe by construction.

These tests read the files; they do not run GitHub. They cover every file
in the folder, so a workflow added later is checked too.
"""

import os
import re

import pytest

from test_start_route import ROOT

try:
    import yaml
except ImportError:  # an older .venv; the pinned CI install has PyYAML
    if os.environ.get("CI"):
        raise
    pytest.skip(
        "PyYAML is missing: run pip install -e .[dev] again",
        allow_module_level=True,
    )

FOLDER = ROOT / ".github" / "workflows"
FILES = sorted(FOLDER.glob("*.yml")) + sorted(FOLDER.glob("*.yaml"))
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
VERSION_NOTE = re.compile(r"^\s*#\s*v\d+(\.\d+)*\s*$")
ENV_DUMP = re.compile(
    r"(get-childitem|gci|get-item|dir|ls)\s+(-path\s+)?env:"
    r"|printenv|\bgetenv\b\s*\(\s*\)|^\s*set\s*$|^\s*env\s*$"
    r"|\[environment\]::getenvironmentvariables|\bos\.environ\s*\)",
    re.IGNORECASE | re.MULTILINE,
)


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def steps_of(workflow):
    for job in workflow["jobs"].values():
        yield from job["steps"]


def triggers(workflow):
    # YAML 1.1 reads the bare word "on" as the boolean True.
    return workflow.get("on", workflow.get(True))


def test_there_is_at_least_the_ci_workflow():
    assert FOLDER / "ci.yml" in FILES


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_the_file_is_valid_yaml_with_jobs(path):
    workflow = load(path)
    assert isinstance(workflow, dict)
    assert workflow["jobs"]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_uses_line_is_a_full_commit_id_with_its_version(path):
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        match = USES.match(line)
        if match is None:
            continue
        count += 1
        assert PINNED.match(match.group(1)), f"not pinned: {line.strip()}"
        assert VERSION_NOTE.match(match.group(2)), f"no version: {line}"
    parsed = sum("uses" in step for step in steps_of(load(path)))
    assert count == parsed


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_floating_runner_image(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"runs-on:.*latest", text)
    assert not re.search(r"^\s*-\s*\S*-latest\s*$", text, re.MULTILINE)
    for job in load(path)["jobs"].values():
        assert re.fullmatch(r"windows-20\d\d", job["runs-on"])


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_github_expression_inside_a_run_block(path):
    for step in steps_of(load(path)):
        assert "${{" not in step.get("run", ""), step["run"]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_the_top_level_permissions_are_read_only(path):
    assert load(path)["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_secret_and_no_environment_dump(path):
    text = path.read_text(encoding="utf-8")
    assert "secrets." not in text
    assert "GITHUB_TOKEN" not in text
    for step in steps_of(load(path)):
        assert not ENV_DUMP.search(step.get("run", "")), step["run"]


def test_the_env_dump_pattern_catches_the_usual_ways():
    for bad in ("Get-ChildItem env:", "gci env:", "printenv", "env", "set"):
        assert ENV_DUMP.search(bad), bad
    assert not ENV_DUMP.search("python -m pytest")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_checkout_does_not_keep_the_token(path):
    for step in steps_of(load(path)):
        if step.get("uses", "").startswith("actions/checkout@"):
            assert step["with"]["persist-credentials"] is False


class TestCi:
    workflow = load(FOLDER / "ci.yml")
    steps = list(steps_of(workflow))
    runs = "\n".join(step.get("run", "") for step in steps)

    def test_it_runs_on_push_and_pull_request(self):
        assert {"push", "pull_request"} <= set(triggers(self.workflow))

    def test_it_uses_a_named_windows_image(self):
        job = self.workflow["jobs"]["check"]
        assert job["runs-on"] == "windows-2025"

    def test_python_is_one_exact_version_like_the_pinned_files(self):
        setup = [s for s in self.steps if "setup-python" in s.get("uses", "")]
        assert len(setup) == 1
        version = setup[0]["with"]["python-version"]
        assert re.fullmatch(r"3\.\d+\.\d+", version)
        header = (ROOT / "requirements" / "dev.txt").read_text()
        made_for = re.search(r"with Python (\d+\.\d+)", header).group(1)
        assert version.startswith(made_for + ".")

    def test_it_installs_only_with_hashes_from_the_pinned_file(self):
        installs = [
            line
            for line in self.runs.splitlines()
            if "pip install" in line and "-e ." not in line
        ]
        assert installs
        for line in installs:
            assert "--require-hashes" in line
            assert re.search(r"-r requirements[\\/]dev\.txt", line)

    def test_it_runs_the_tests_and_both_linters(self):
        assert "-m pytest" in self.runs
        assert "-m flake8" in self.runs
        assert "-m black --check ." in self.runs

    def test_the_program_is_installed_without_fetching_anything(self):
        installs = [line for line in self.runs.splitlines() if "-e ." in line]
        assert len(installs) == 1
        assert "--no-deps" in installs[0]
        assert "--no-build-isolation" in installs[0]
