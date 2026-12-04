"""The workflow files under .github/workflows are safe by construction.

These tests read the files; they do not run GitHub. They cover every file
in the folder, so a workflow added later is checked too.
"""

import os
import re

import pytest

from pchealth import release_facts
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


INNO_URL = (
    "https://github.com/jrsoftware/issrc/releases/download/"
    "is-6_7_3/innosetup-6.7.3.exe"
)
# The SHA-256 the winget manifest for JRSoftware.InnoSetup 6.7.3 publishes.
INNO_SHA256 = (
    "9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732"
)
INNO_FLAGS = "'/CURRENTUSER', '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'"


def steps_in(job):
    return job["steps"]


def run_of(step):
    return step.get("run", "")


def index_of(job, needle):
    """The position of the first step whose script or action has ``needle``."""
    for number, step in enumerate(steps_in(job)):
        if needle in run_of(step) or needle in step.get("uses", ""):
            return number
    raise AssertionError(f"no step has {needle!r}")


def pinned_python(job):
    setup = [s for s in steps_in(job) if "setup-python" in s.get("uses", "")]
    assert len(setup) == 1
    return setup[0]["with"]["python-version"]


def inno_step(job):
    found = [s for s in steps_in(job) if "INNO_URL" in s.get("env", {})]
    assert len(found) == 1
    return found[0]


class TestCi:
    workflow = load(FOLDER / "ci.yml")
    jobs = workflow["jobs"]
    steps = list(steps_of(workflow))
    runs = "\n".join(step.get("run", "") for step in steps)

    def test_it_runs_on_push_and_pull_request(self):
        assert {"push", "pull_request"} <= set(triggers(self.workflow))

    def test_it_uses_named_windows_images(self):
        assert self.jobs["check"]["runs-on"] == "windows-2025"
        assert self.jobs["build"]["runs-on"] == "windows-2025"
        assert self.jobs["old-windows"]["runs-on"] == "windows-2022"

    def test_python_is_one_exact_version_like_the_pinned_files(self):
        header = (ROOT / "requirements" / "dev.txt").read_text()
        made_for = re.search(r"with Python (\d+\.\d+)", header).group(1)
        for name in ("check", "build"):
            version = pinned_python(self.jobs[name])
            assert re.fullmatch(r"3\.\d+\.\d+", version)
            assert version.startswith(made_for + ".")

    def test_it_installs_only_with_hashes_from_the_pinned_file(self):
        installs = [
            line
            for line in self.runs.splitlines()
            if "pip install" in line and "-e ." not in line
        ]
        assert len(installs) == 2
        for line in installs:
            assert "--require-hashes" in line
            assert re.search(r"-r requirements[\\/]dev\.txt", line)

    def test_it_runs_the_tests_and_both_linters(self):
        checks = "\n".join(map(run_of, steps_in(self.jobs["check"])))
        assert "-m pytest" in checks
        assert "-m flake8" in checks
        assert "-m black --check ." in checks

    def test_the_program_is_installed_without_fetching_anything(self):
        installs = [line for line in self.runs.splitlines() if "-e ." in line]
        assert len(installs) == 2
        for line in installs:
            assert "--no-deps" in line
            assert "--no-build-isolation" in line

    def test_the_build_job_installs_inno_setup_by_digest_before_building(self):
        job = self.jobs["build"]
        step = inno_step(job)
        assert step["env"]["INNO_URL"] == INNO_URL
        assert step["env"]["INNO_SHA256"] == INNO_SHA256
        script = step["run"]
        assert INNO_FLAGS in script
        assert "-ne $env:INNO_SHA256" in script
        assert script.index("-ne $env:INNO_SHA256") < script.index(
            "Start-Process"
        )
        assert index_of(job, "INNO_URL") < index_of(job, "build_installer.py")

    def test_the_build_job_builds_with_the_one_command(self):
        runs = "\n".join(map(run_of, steps_in(self.jobs["build"])))
        assert re.search(r"python\.exe build_installer\.py\s", runs)

    def test_the_build_job_runs_both_opt_in_tests_on_real_builds(self):
        by_file = {}
        for step in steps_in(self.jobs["build"]):
            for name in ("test_real_build", "test_real_installer"):
                if name in run_of(step):
                    by_file[name] = step
        assert by_file["test_real_build"]["env"] == {
            "PCHEALTH_RUN_BUILD_TEST": "1"
        }
        assert by_file["test_real_installer"]["env"] == {
            "PCHEALTH_RUN_INSTALLER_TEST": "1"
        }

    def test_the_build_job_hands_only_the_installer_files_on(self):
        job = self.jobs["build"]
        step = steps_in(job)[index_of(job, "upload-artifact")]
        assert step["with"]["path"] == "dist/installer/*"
        assert step["with"]["if-no-files-found"] == "error"

    def test_the_refusal_check_runs_on_windows_before_11(self):
        job = self.jobs["old-windows"]
        assert job["needs"] == "build"
        script = "\n".join(map(run_of, steps_in(job)))
        assert "OSVersion.Version.Build" in script
        assert "-ge 22000" in script

    def test_the_refusal_check_runs_the_installer_silently_with_a_log(self):
        script = "\n".join(map(run_of, steps_in(self.jobs["old-windows"])))
        assert "'/VERYSILENT', '/SUPPRESSMSGBOXES', \"/LOG=$log\"" in script

    def test_the_refusal_check_demands_exit_code_1_and_no_program_folder(self):
        script = "\n".join(map(run_of, steps_in(self.jobs["old-windows"])))
        assert "$run.ExitCode -ne 1" in script
        name = release_facts.DISPLAY_NAME
        assert f"'{name}*'" in script
        assert script.index("$run.ExitCode -ne 1") < script.index(f"'{name}*'")

    def test_the_refusal_check_looks_for_the_windows_11_sentence(self):
        script = "\n".join(map(run_of, steps_in(self.jobs["old-windows"])))
        sentence = re.search(r"\$sentence = '([^']+)'", script).group(1)
        text = (ROOT / "packaging" / "installer.iss").read_text()
        assert sentence in text


class TestRelease:
    workflow = load(FOLDER / "release.yml")
    build = workflow["jobs"]["build"]
    draft = workflow["jobs"]["draft"]

    def test_it_runs_only_on_a_version_tag(self):
        assert triggers(self.workflow) == {"push": {"tags": ["v*"]}}

    def test_only_the_draft_job_can_write(self):
        assert self.build["permissions"] == {"contents": "read"}
        assert self.draft["permissions"] == {"contents": "write"}
        assert self.draft["needs"] == "build"
        assert set(self.workflow["jobs"]) == {"build", "draft"}

    def test_the_token_is_used_only_in_the_job_that_can_write(self):
        assert "github.token" in str(self.draft)
        assert "github.token" not in str(self.build)

    def test_the_draft_job_runs_no_repository_code(self):
        steps = steps_in(self.draft)
        assert not [s for s in steps if "checkout" in s.get("uses", "")]
        assert "python" not in "\n".join(map(run_of, steps))

    def test_the_tag_is_checked_with_the_function_from_the_environment(self):
        step = steps_in(self.build)[index_of(self.build, "release_tag")]
        assert step["env"] == {"TAG": "${{ github.ref_name }}"}
        assert "python -m release_tag $env:TAG" in step["run"]
        assert "github." not in step["run"]

    def test_the_whole_history_is_fetched_and_the_commit_must_be_on_main(self):
        checkout = steps_in(self.build)[index_of(self.build, "checkout")]
        assert checkout["with"]["fetch-depth"] == 0
        step = steps_in(self.build)[index_of(self.build, "merge-base")]
        assert "merge-base --is-ancestor $commit refs/remotes/origin/main" in (
            step["run"]
        )
        assert "rev-parse HEAD" in step["run"]
        assert "exit 1" in step["run"]

    def test_the_build_steps_come_in_the_promised_order(self):
        order = [
            index_of(self.build, needle)
            for needle in (
                "release_tag",
                "merge-base",
                "--require-hashes",
                "INNO_URL",
                "-m pytest",
                "build_installer.py",
                "GITHUB_STEP_SUMMARY",
                "upload-artifact",
            )
        ]
        assert order == sorted(order)
        assert len(set(order)) == len(order)

    def test_the_build_job_installs_inno_setup_like_ci(self):
        mine = inno_step(self.build)
        assert mine == inno_step(TestCi.jobs["build"])
        assert mine["env"]["INNO_SHA256"] == INNO_SHA256

    def test_the_summary_holds_the_commit_and_the_digest(self):
        step = steps_in(self.build)[
            index_of(self.build, "GITHUB_STEP_SUMMARY")
        ]
        assert "rev-parse HEAD" in step["run"]
        assert "- Commit: $commit" in step["run"]
        assert "- SHA-256: $digest" in step["run"]
        assert "Get-FileHash -Algorithm SHA256" in step["run"]

    def test_the_installer_its_checksum_and_the_program_folder_are_kept(self):
        uploads = [
            s["with"]
            for s in steps_in(self.build)
            if "upload-artifact" in s.get("uses", "")
        ]
        assert {u["name"]: u["path"] for u in uploads} == {
            "installer": "dist/installer/*",
            "program-folder": f"dist/{release_facts.DISPLAY_NAME}",
        }
        assert all(u["if-no-files-found"] == "error" for u in uploads)

    def test_the_published_release_is_refused_before_anything_is_made(self):
        refuse = index_of(self.draft, "isDraft")
        create = index_of(self.draft, "gh release create")
        assert refuse < create
        script = run_of(steps_in(self.draft)[refuse])
        assert "-not $_.isDraft" in script
        assert "$LASTEXITCODE -ne 0" in script
        assert script.count("exit 1") >= 2

    def test_the_release_is_only_ever_a_draft(self):
        script = "\n".join(map(run_of, steps_in(self.draft)))
        assert "gh release create" in script
        assert "--draft --verify-tag" in script
        for forbidden in (
            "--draft=false",
            "--latest",
            "--prerelease=false",
            "gh release edit $env:TAG --draft",
            "gh api",
        ):
            assert forbidden not in script
        assert script.count("gh release") == script.count("--repo")

    def test_only_the_installer_and_its_checksum_are_attached(self):
        text = str(self.draft)
        assert "program-folder" not in text
        downloads = [
            s["with"]
            for s in steps_in(self.draft)
            if "download-artifact" in s.get("uses", "")
        ]
        assert [d["name"] for d in downloads] == ["installer"]
        script = "\n".join(map(run_of, steps_in(self.draft)))
        assert "$installer $checksum --clobber" in script
        assert "$installer $checksum --draft" in script


class TestReleasingGuide:
    text = (ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8")

    def test_it_has_numbered_steps(self):
        assert re.search(r"^1\. ", self.text, re.MULTILINE)
        assert re.search(r"^6\. ", self.text, re.MULTILINE)

    def test_it_covers_the_check_before_publishing(self):
        for needle in (
            "program-folder",
            "leakguard scan --tree",
            "Get-FileHash -Algorithm SHA256",
            "run summary",
        ):
            assert needle in self.text, needle

    def test_it_offers_both_optional_settings(self):
        assert "**Tag protection.**" in self.text
        assert "**Immutable releases.**" in self.text

    def test_it_says_a_published_tag_is_refused(self):
        assert "already published" in self.text
