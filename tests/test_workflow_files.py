"""The workflow files under .github/workflows are safe by construction.

These tests read the files; they do not run GitHub. They cover every file
in the folder, so a workflow added later is checked too.
"""

import os
import re
import tomllib

import pytest

from streammedic import release_facts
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


def uploads_of(path):
    return [
        step
        for step in steps_of(load(path))
        if "upload-artifact" in step.get("uses", "")
    ]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_artifact_upload_may_overwrite_so_a_full_rerun_works(path):
    if path.name == "release.yml":
        pytest.skip("release.yml names its artifacts by run attempt instead")
    uploads = uploads_of(path)
    assert uploads
    for step in uploads:
        assert step["with"]["overwrite"] is True, step["with"]["name"]


RELEASE = FOLDER / "release.yml"


def release_jobs():
    jobs = load(RELEASE)["jobs"]
    return jobs["build"], jobs["draft"]


def names_step(build):
    found = [s for s in steps_in(build) if s.get("id") == "names"]
    assert len(found) == 1
    return found[0]


def test_the_release_artifacts_are_named_by_run_attempt_and_never_replaced():
    build, _ = release_jobs()
    step = names_step(build)
    assert step["env"] == {"ATTEMPT": "${{ github.run_attempt }}"}
    script = run_of(step)
    assert "installer=installer-attempt-$env:ATTEMPT" in script
    assert "folder=program-folder-attempt-$env:ATTEMPT" in script
    uploads = uploads_of(RELEASE)
    assert [u["with"]["name"] for u in uploads] == [
        "${{ steps.names.outputs.installer }}",
        "${{ steps.names.outputs.folder }}",
    ]
    for upload in uploads:
        assert upload["with"].get("overwrite") is not True
    # The names are made before the first upload uses them.
    assert steps_in(build).index(step) < index_of(build, "upload-artifact")


def test_the_build_job_reports_the_names_and_the_draft_job_downloads_by_them():
    build, draft = release_jobs()
    assert build["outputs"]["installer-artifact"] == (
        "${{ steps.names.outputs.installer }}"
    )
    assert build["outputs"]["folder-artifact"] == (
        "${{ steps.names.outputs.folder }}"
    )
    assert build["outputs"]["attempt"] == "${{ steps.names.outputs.attempt }}"
    assert '"attempt=$env:ATTEMPT"' in run_of(names_step(build))
    assert draft["needs"] == "build"
    downloads = [
        s for s in steps_in(draft) if "download-artifact" in s.get("uses", "")
    ]
    assert len(downloads) == 1
    assert downloads[0]["with"]["name"] == (
        "${{ needs.build.outputs.installer-artifact }}"
    )
    # An empty name would download every artifact of the run.
    guard = steps_in(draft)[0]
    assert guard["env"] == {
        "ARTIFACT": "${{ needs.build.outputs.installer-artifact }}",
        "ATTEMPT": "${{ needs.build.outputs.attempt }}",
    }
    assert "IsNullOrWhiteSpace($env:ARTIFACT)" in run_of(guard)
    assert "IsNullOrWhiteSpace($env:ATTEMPT)" in run_of(guard)
    assert "exit 1" in run_of(guard)
    assert steps_in(draft).index(guard) < steps_in(draft).index(downloads[0])


def test_the_draft_notes_name_the_commit_and_the_attempt_of_the_build():
    # After "Re-run failed jobs" the draft job is a later attempt than the
    # build whose files it uses, so its own github.run_attempt is wrong.
    _, draft = release_jobs()
    assert "github.run_attempt" not in str(draft)
    found = [s for s in steps_in(draft) if "gh release create" in run_of(s)]
    assert len(found) == 1
    step = found[0]
    assert step["env"]["ATTEMPT"] == "${{ needs.build.outputs.attempt }}"
    assert step["env"]["COMMIT"] == "${{ needs.build.outputs.commit }}"
    script = run_of(step)
    assert "$env:COMMIT" in script.split("--notes")[0]
    assert "run attempt $env:ATTEMPT" in script


GUARD = "STREAMMEDIC_INSTALL_SMOKE_ON_RUNNER"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_the_smoke_guard_variable_is_set_only_on_the_smoke_step(path):
    workflow = load(path)
    assert GUARD not in str(workflow.get("env", {}))
    for job in workflow["jobs"].values():
        assert GUARD not in str(job.get("env", {}))
        for step in job["steps"]:
            if GUARD in step.get("env", {}):
                assert step["env"] == {GUARD: "1"}
                assert "install_smoke.py" in step["run"]
            else:
                assert "install_smoke.py" not in step.get("run", "")


def smoke_step_of(job):
    found = [s for s in steps_in(job) if "install_smoke.py" in run_of(s)]
    assert len(found) == 1
    script = run_of(found[0])
    # The one installer file that is uploaded, started from the venv, and
    # a failure stops the job.
    assert (
        "Get-ChildItem -LiteralPath dist\\installer -Filter '*.exe'" in script
    )
    assert ".venv\\Scripts\\python.exe install_smoke.py" in script
    assert "$installer.FullName" in script
    assert "if ($LASTEXITCODE -ne 0) { exit 1 }" in script
    return found[0]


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


def python_versions():
    """(file, job, version) for every job of every workflow that sets up
    Python."""
    found = []
    for path in FILES:
        for name, job in load(path)["jobs"].items():
            if any("setup-python" in s.get("uses", "") for s in job["steps"]):
                found.append((path.name, name, pinned_python(job)))
    return found


def minor_of(version):
    return re.match(r"(\d+\.\d+)", version).group(1)


def test_python_is_one_exact_version_like_the_pinned_files_in_every_job():
    header = (ROOT / "requirements" / "dev.txt").read_text()
    made_for = re.search(r"with Python (\d+\.\d+)", header).group(1)
    found = python_versions()
    # Both CI jobs and the release build job; a job added later is read too.
    assert {(f, j) for f, j, _ in found} >= {
        ("ci.yml", "check"),
        ("ci.yml", "build"),
        ("release.yml", "build"),
    }
    for file, job, version in found:
        assert re.fullmatch(r"3\.\d+\.\d+", version), (file, job)
        assert version.startswith(made_for + "."), (file, job, version)


def supported_minor():
    with (ROOT / "pyproject.toml").open("rb") as handle:
        spec = tomllib.load(handle)["project"]["requires-python"]
    found = re.fullmatch(r">=\s*(\d+\.\d+)", spec)
    assert found, f"requires-python {spec!r} is not of the form >=3.N"
    return found.group(1)


def test_the_project_supports_the_python_the_workflows_test_with():
    supported = supported_minor()
    for file, job, version in python_versions():
        assert minor_of(version) == supported, (file, job, version)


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
            "STREAMMEDIC_RUN_BUILD_TEST": "1"
        }
        assert by_file["test_real_installer"]["env"] == {
            "STREAMMEDIC_RUN_INSTALLER_TEST": "1"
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

    def test_the_refusal_check_requires_windows_11_in_the_log(self):
        script = "\n".join(map(run_of, steps_in(self.jobs["old-windows"])))
        assert "-SimpleMatch -Pattern 'Windows 11' -Quiet" in script
        # A missing log, or a log without the words, stops the job.
        assert "-not (Test-Path -LiteralPath $log)" in script
        assert "-not (Select-String -LiteralPath $log" in script
        # Only the part that is not going to change is matched, and the
        # installer script still says it in its refusal message.
        text = (ROOT / "packaging" / "installer.iss").read_text()
        messages = text.split("[Messages]")[1].split("\n[")[0]
        assert "Windows 11" in messages

    def test_the_refusal_check_has_no_warning_only_outcome(self):
        script = "\n".join(map(run_of, steps_in(self.jobs["old-windows"])))
        assert "::warning" not in script
        assert "$found" not in script
        # Every one of the three conditions ends in exit 1.
        for condition in (
            "$run.ExitCode -ne 1",
            "Test-Path -Path (Join-Path $programs",
            "-not (Select-String -LiteralPath $log",
        ):
            after = script.split(condition, 1)[1]
            assert "exit 1" in after.split("}", 1)[0], condition

    def test_the_build_job_installs_the_uploaded_installer_before_upload(self):
        job = self.jobs["build"]
        step = smoke_step_of(job)
        assert step["env"] == {GUARD: "1"}
        assert "--keep-folder" not in run_of(step)
        smoke = index_of(job, "install_smoke.py")
        assert index_of(job, "build_installer.py") < smoke
        assert index_of(job, "test_real_installer") < smoke
        assert smoke < index_of(job, "upload-artifact")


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
                "install_smoke.py",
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

    def test_the_installer_is_smoke_installed_before_anything_is_uploaded(
        self,
    ):
        step = smoke_step_of(self.build)
        assert step["env"] == {GUARD: "1"}
        smoke = index_of(self.build, "install_smoke.py")
        assert smoke < index_of(self.build, "upload-artifact")
        assert smoke < index_of(self.build, "GITHUB_STEP_SUMMARY")
        assert index_of(self.build, "build_installer.py") < smoke

    def test_the_folder_the_installer_made_is_what_gets_scanned(self):
        step = smoke_step_of(self.build)
        copy = re.search(r"--keep-folder (\S+)", run_of(step)).group(1)
        uploads = {
            s["with"]["name"]: s["with"]["path"]
            for s in steps_in(self.build)
            if "upload-artifact" in s.get("uses", "")
        }
        folder = uploads["${{ steps.names.outputs.folder }}"]
        assert copy.replace("\\", "/") == folder
        # Not the folder before it was wrapped into the setup file.
        assert folder != f"dist/{release_facts.DISPLAY_NAME}"

    def test_the_build_job_reports_the_commit_it_built(self):
        assert self.build["outputs"]["commit"] == (
            "${{ steps.built.outputs.commit }}"
        )
        step = steps_in(self.build)[index_of(self.build, "GITHUB_OUTPUT")]
        assert step["id"] == "built"
        assert "git rev-parse HEAD" in step["run"]
        assert "commit=$commit" in step["run"]
        assert index_of(self.build, "build_installer.py") < index_of(
            self.build, "GITHUB_OUTPUT"
        )

    def test_the_installer_its_checksum_and_the_program_folder_are_kept(self):
        uploads = [
            s["with"]
            for s in steps_in(self.build)
            if "upload-artifact" in s.get("uses", "")
        ]
        assert {u["name"]: u["path"] for u in uploads} == {
            "${{ steps.names.outputs.installer }}": "dist/installer/*",
            "${{ steps.names.outputs.folder }}": "dist/installed-program",
        }
        assert all(u["if-no-files-found"] == "error" for u in uploads)

    def test_any_existing_release_is_refused_before_anything_is_made(self):
        refuse = index_of(self.draft, "gh release list")
        create = index_of(self.draft, "gh release create")
        assert refuse < create
        script = run_of(steps_in(self.draft)[refuse])
        # Drafts count too: nothing filters on isDraft.
        assert "-not $_.isDraft" not in script
        assert "$_.isDraft" not in script
        assert "$same.Count -gt 0" in script
        assert "delete the draft by hand" in script
        assert "$LASTEXITCODE -ne 0" in script
        assert script.count("exit 1") >= 2

    def test_the_draft_job_only_creates(self):
        script = "\n".join(map(run_of, steps_in(self.draft)))
        for forbidden in (
            "--clobber",
            "gh release upload",
            "gh release edit",
            "gh release delete",
        ):
            assert forbidden not in script
        assert script.count("gh release create") == 1
        assert "gh release list" in script
        # Listing happens once, in the refusing step, not in the creating one.
        creating = run_of(steps_in(self.draft)[index_of(self.draft, "create")])
        assert "gh release list" not in creating

    def test_the_tag_must_still_point_at_the_built_commit(self):
        index = index_of(self.draft, "BUILT_COMMIT")
        step = steps_in(self.draft)[index]
        assert step["env"]["BUILT_COMMIT"] == (
            "${{ needs.build.outputs.commit }}"
        )
        script = run_of(step)
        # A tag object is followed to the commit under it ("peeled").
        assert "git/ref/tags/$env:TAG" in script
        assert "git/tags/$sha" in script
        assert "$type -eq 'tag'" in script
        assert "$type -ne 'commit'" in script
        assert "$sha -ne $env:BUILT_COMMIT" in script
        assert "IsNullOrWhiteSpace($env:BUILT_COMMIT)" in script
        assert script.count("exit 1") >= 4
        assert index_of(self.draft, "isDraft") < index
        assert index < index_of(self.draft, "gh release create")

    def test_the_draft_job_only_reads_with_gh_api(self):
        script = "\n".join(map(run_of, steps_in(self.draft)))
        calls = re.findall(r"gh api [^\n]*", script)
        assert calls
        for call in calls:
            assert not re.search(
                r"(-X|--method|-f|-F|--field|--raw-field|--input)\b", call
            ), call

    def test_the_release_is_only_ever_a_draft(self):
        script = "\n".join(map(run_of, steps_in(self.draft)))
        assert "gh release create" in script
        assert "--draft --verify-tag" in script
        for forbidden in (
            "--draft=false",
            "--latest",
            "--prerelease=false",
            "gh release edit $env:TAG --draft",
        ):
            assert forbidden not in script
        assert script.count("gh release") == script.count("--repo")
        # Every gh call that can change something names its repository.

    def test_only_the_installer_and_its_checksum_are_attached(self):
        text = str(self.draft)
        assert "program-folder" not in text
        downloads = [
            s["with"]
            for s in steps_in(self.draft)
            if "download-artifact" in s.get("uses", "")
        ]
        assert [d["name"] for d in downloads] == [
            "${{ needs.build.outputs.installer-artifact }}"
        ]
        script = "\n".join(map(run_of, steps_in(self.draft)))
        assert "$installer $checksum --draft" in script


class TestReleasingGuide:
    text = (ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8")

    def test_it_has_numbered_steps(self):
        assert re.search(r"^1\. ", self.text, re.MULTILINE)
        assert re.search(r"^6\. ", self.text, re.MULTILINE)

    def test_it_covers_the_check_before_publishing(self):
        for needle in (
            "program-folder-attempt-",
            "leakguard scan --tree",
            "publish_check.py",
            "run summary",
        ):
            assert needle in self.text, needle

    def test_the_tag_ruleset_is_a_numbered_step_before_the_first_release(
        self,
    ):
        before = self.text.index("## Before the first release")
        making = self.text.index("## Making a release")
        optional = self.text.index("## One optional GitHub setting")
        section = self.text[before:making]
        assert re.search(r"^1\. \*\*Protect the release tags", section, re.M)
        for needle in ("`v*`", "Restrict updates", "Restrict deletions"):
            assert needle in section, needle
        assert "not an option" in section
        # The ruleset is no longer one of the optional settings.
        assert "Tag protection" not in self.text[optional:]
        assert "**Immutable releases.**" in self.text[optional:]

    def test_the_tag_check_asks_the_remote_and_resolves_an_annotated_tag(
        self,
    ):
        assert 'git ls-remote --tags origin "v<version>" "v<version>^{}"' in (
            self.text
        )
        assert 'git rev-parse "v<version>^{commit}"' in self.text
        assert "`git rev-parse v<version>`" not in self.text
        assert "just before you press Publish" in self.text

    def test_it_says_who_can_download_the_files_before_the_scan(self):
        start = self.text.index("## Who can download the run's files")
        paragraph = self.text[start : self.text.index("\n## ", start + 5)]
        for needle in (
            "signed-in GitHub user",
            "before you have scanned",
            "nothing that the public source does not hold",
            "confirmation",
            "leak scan that runs on every commit and push",
        ):
            assert " ".join(paragraph.split()).count(needle), needle

    def test_it_says_any_existing_release_is_refused(self):
        assert "already published" in self.text
        assert "delete the draft" in self.text.lower()
        assert "never replaces files" in self.text

    def check_section(self):
        """The text of "The check before publishing", spaces made single."""
        start = self.text.index("## The check before publishing")
        end = self.text.index("\n## ", start + 5)
        return self.text[start:end]

    def test_it_scans_the_installed_folder_and_the_setup_file(self):
        section = self.check_section()
        flat = " ".join(section.split())
        assert "Do all four parts" in flat
        assert "Download the two things to check" in flat
        assert "second new, empty folder, with nothing else in it" in flat
        assert re.search(
            r'publish_check\.py "<the program folder>" "<the setup folder>"',
            section,
        )
        assert "run summary" in flat
        assert "draft's notes" in flat

    def test_it_states_the_two_rules_and_what_is_never_accepted(self):
        flat = " ".join(self.check_section().split())
        for needle in (
            "`unins000.dat` at the top of the program folder",
            "`runneradmin` is the only account named",
            r"`_internal\PySide6` or `_internal\shiboken6`",
            "same SHA-256 digest",
            "version pinned in the `requirements` folder",
            r"under `_internal\streammedic`",
            "any finding in the setup file's folder",
            "cannot read",
            "never prints the text a finding matched",
            "Never change the check's rules",
            "the PySide6 or shiboken6 package",
            # A file whose search stopped early: what the tool really does.
            "When the scanner stopped searching a file early",
            "accepted only when one of the two rules above, which read the"
            " whole file themselves, accepts it",
            "a file the scanner lists that the check did not find",
            "not a plain account name",
            "only begins with `runneradmin`",
            "in any letter case",
            "by the name and version in its own record",
            "installer under the name the build gives it",
            "the check does not read the setup file at all",
            # A settings or baseline file in either folder stops the check.
            "a settings file (.leakguard.toml)",
            "`.leakguard-baseline`",
            "in any letter case, in any subfolder",
            "does not scan that folder",
            # Any link or junction, to a file or a folder, is refused.
            "a link or junction, to a file or a folder",
            "can hide a real finding",
        ):
            assert needle in flat, needle
        # The by-hand way of judging findings is gone, not kept beside it.
        assert "Accept these when" not in flat
        assert "a link to another folder" not in flat
        assert "Get-FileHash" not in flat

    def test_it_quotes_the_checks_own_last_lines(self):
        flat = " ".join(self.check_section().split())
        script = (ROOT / "publish_check.py").read_text(encoding="utf-8")
        for words in (
            "Nothing left to judge",
            "need your judgment",
            "NOT ACCEPTED",
        ):
            assert words in flat, words
            assert words in script, words

    def test_it_describes_what_the_check_prints(self):
        flat = " ".join(self.check_section().split())
        for needle in (
            "the folder the leak scanner was loaded from",
            "the names of the checks that made them",
            "it says how many other names there are",
            "searched as raw bytes, without unpacking or decoding them",
            "the four lines about what the check is for",
            # Two lines it prints only sometimes.
            "a line saying your scanner's machine settings file was left out",
            '"The setup file was not read"',
        ):
            assert needle in flat, needle
        assert "without opening them" not in flat
        # It no longer promises a list of every account name.
        assert "lists every account name" not in flat

    def test_it_names_each_start_up_failure_by_the_checks_own_words(self):
        import publish_check

        flat = " ".join(self.check_section().split())
        assert "exit code 2" in flat
        for constant, opening in (
            (
                publish_check.NO_SCANNER,
                "The leak scanner cannot be run: Python",
            ),
            (
                publish_check.NO_SCANNER_CHILD,
                "The leak scanner cannot be run: a separate Python",
            ),
            (
                publish_check.NO_SCANNER_PARTS,
                "The leak scanner cannot be run safely",
            ),
        ):
            assert constant.startswith(opening), opening
            assert opening in flat, opening
        script = (ROOT / "publish_check.py").read_text(encoding="utf-8")
        for words in (
            "Start the check from outside the folders it checks",
            "PYTHONPATH has an empty or relative entry",
            "is not a folder",
        ):
            assert words in " ".join(script.split()), words
            assert words in flat, words

    def test_its_diagnostic_command_keeps_the_checks_isolation(self):
        section = self.check_section()
        flat = " ".join(section.split())
        assert '$env:USERPROFILE = "<a new, empty folder>"' in section
        assert "$env:L2GUARD_PERSONAL" in section
        assert 'python -P -m leakguard scan --tree "<the folder>"' in section
        assert "may show less than the check saw" in flat
