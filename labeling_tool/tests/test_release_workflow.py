"""release.yml's two paths and test.yml, as far as they can be checked
without running them on GitHub.

Build once, publish that build: a manual run with `version` is a release
candidate, and the tag of the same commit publishes its packages
(packaging/candidate.py decides, test_release_candidate.py tests that
decision). What is checked here is the wiring around it -- above all that
the release job can run in exactly two states and no failed, cancelled or
skipped build can ever lead to a release.
"""
import itertools
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"

sys.path.insert(0, str(REPO / "packaging"))
import candidate  # noqa: E402

needs_bash = pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                                reason="runs the workflow's bash steps")


def _load(name: str) -> dict:
    data = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as the boolean true
    data["on"] = data.pop(True) if True in data else data["on"]
    return data


def _text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _code(name: str) -> str:
    """The workflow without its comments."""
    return "\n".join(line for line in _text(name).splitlines() if not line.strip().startswith("#"))


RELEASE = _load("release.yml")
JOBS = RELEASE["jobs"]
BUILDS = ("build-windows", "build-linux", "build-macos")


def _step(job: str, name: str) -> dict:
    return next(s for s in JOBS[job]["steps"] if s.get("name") == name)


# ---- a release candidate: a manual run with `version` -----------------------

def test_a_manual_run_takes_a_version_and_still_only_two_triggers_exist():
    assert set(RELEASE["on"]) == {"workflow_dispatch", "push"}
    assert RELEASE["on"]["push"] == {"tags": ["v*"]}
    version = RELEASE["on"]["workflow_dispatch"]["inputs"]["version"]
    assert version["type"] == "string" and version["default"] == ""


def test_the_typed_version_is_never_pasted_into_a_script():
    """It is typed by hand: inside a `run:` it would be shell code. It
    reaches scripts as an environment variable, and `plan` refuses anything
    but digits and dots before a build job starts."""
    assert RELEASE["env"]["LT_INPUT_VERSION"] == "${{ inputs.version }}"
    for name in ("release.yml", "macos.yml"):
        for job in _load(name)["jobs"].values():
            for step in job.get("steps", []):
                assert "inputs." not in step.get("run", ""), (name, step.get("name"))


def test_a_candidate_is_compressed_and_size_checked_like_the_release_it_becomes():
    switch = RELEASE["env"]["LT_RELEASE_COMPRESSION"]
    assert "inputs.version != ''" in switch and "github.ref_type == 'tag'" in switch
    # and nothing decides compression or a ceiling by looking at the ref itself
    code = _code("release.yml")
    for other in ("GITHUB_REF_TYPE -ne 'tag'", '"$GITHUB_REF_TYPE" != "tag"'):
        assert other not in code


def test_a_candidates_packages_are_kept_seven_days_and_a_test_builds_three():
    for job in ("build-windows", "build-linux"):
        uploads = [s for s in JOBS[job]["steps"]
                   if s.get("uses", "").startswith("actions/upload-artifact@")
                   and s["with"]["name"].startswith("LM_LabelingTool-")]
        assert len(uploads) == 1
        assert uploads[0]["with"]["retention-days"] == "${{ inputs.version != '' && 7 || 3 }}"
    mac = [s for s in _load("macos.yml")["jobs"]["build-macos"]["steps"]
           if s.get("uses", "").startswith("actions/upload-artifact@")
           and s["with"]["name"].startswith("LM_LabelingTool-")]
    assert len(mac) == 1 and mac[0]["with"]["retention-days"] == 7


def test_the_artifact_names_are_the_ones_the_tag_looks_for():
    """candidate.artifact_names() and the three upload steps are one
    contract: LT_VERSION is "v<version>" for a tag and for a candidate."""
    uploads = [s["with"]["name"]
               for jobs in (JOBS, _load("macos.yml")["jobs"]) for job in jobs.values()
               for s in job.get("steps", [])
               if s.get("uses", "").startswith("actions/upload-artifact@")]
    published = {n.replace("${{ env.LT_VERSION }}", "v0.2.28").replace("${{ matrix.platform }}", "macos-arm64")
                 for n in uploads if n.startswith("LM_LabelingTool-")}
    assert published == set(candidate.artifact_names("0.2.28").values())
    # everything else a run uploads must stay out of the release job's pattern
    assert len(uploads) == 7 and len(published) == 3


@needs_bash
@pytest.mark.parametrize("ref_type, ref_name, given, expected", [
    ("tag", "v0.2.28", "", "v0.2.28"),
    ("branch", "main", "0.2.28", "v0.2.28"),          # the candidate: named as the tag's build
    ("branch", "main", "", "0.0.0-dev-abc1234"),
    ("tag", "v0.2.28-rc1", "", None),
    ("branch", "main", "0.2.28-rc1", None),
    ("branch", "main", "v0.2.28", None),
    ("branch", "main", "0.2.28 x", None),
])
def test_the_linux_version_is_the_typed_one_the_tags_or_a_dev_one(tmp_path, ref_type, ref_name, given, expected):
    out = tmp_path / "env"
    result = subprocess.run(["bash", "-e", "-c", _step("build-linux", "Version")["run"]],
                            capture_output=True, text=True, env={
        **os.environ, "GITHUB_REF_TYPE": ref_type, "GITHUB_REF_NAME": ref_name,
        "LT_INPUT_VERSION": given, "GITHUB_SHA": "abc1234def", "GITHUB_ENV": str(out)})
    if expected is None:
        assert result.returncode != 0 and not out.exists()
    else:
        assert out.read_text() == f"LT_VERSION={expected}\n", result.stderr


def test_the_windows_version_is_decided_the_same_way():
    run = _step("build-windows", "Version")["run"]
    typed, tag, dev = (run.index("if ($env:LT_INPUT_VERSION) {"),
                       run.index("} elseif ($env:GITHUB_REF_TYPE -eq 'tag') {"), run.index("} else {"))
    assert typed < tag < dev
    # \z, not $: .NET's $ also matches before a final newline
    assert r"$env:LT_INPUT_VERSION -notmatch '^\d+(\.\d+)*\z'" in run
    assert '$ver = "v" + $env:LT_INPUT_VERSION' in run


# ---- plan: the first job -----------------------------------------------------

def test_plan_runs_first_and_every_other_job_waits_for_it():
    assert "needs" not in JOBS["plan"] and "if" not in JOBS["plan"]
    for name in BUILDS:
        assert JOBS[name]["needs"] == "plan"
        # a build runs for "build" only: an empty or unexpected answer builds nothing
        assert JOBS[name]["if"] == "needs.plan.outputs.path == 'build'"
    assert JOBS["release"]["needs"] == ["plan", *BUILDS]
    assert set(JOBS) == {"plan", "release", *BUILDS}


def test_plan_can_read_runs_and_artifacts_and_write_nothing():
    assert RELEASE["permissions"] == {"contents": "read"}
    assert JOBS["plan"]["permissions"] == {"contents": "read", "actions": "read"}
    assert JOBS["release"]["permissions"] == {"contents": "write", "actions": "read"}
    assert JOBS["build-linux"]["permissions"] == {"contents": "read", "packages": "write"}
    for name in ("build-windows", "build-macos"):
        assert "permissions" not in JOBS[name]
    assert "write" not in str(_load("macos.yml")["permissions"]) + str(_load("test.yml")["permissions"])


def test_the_korean_notes_are_checked_first_on_both_paths():
    """Before any build and before the lookup: the candidate path has no
    build job left to check them, and the release job is the last place to
    find out."""
    steps = JOBS["plan"]["steps"]
    names = [s.get("name") for s in steps]
    notes = _step("plan", "Check the tag's Korean release notes")
    assert notes["if"] == "github.ref_type == 'tag'"
    assert "git fetch --force origin" in notes["run"] and "release_notes.py check" in notes["run"]
    assert names.index(notes["name"]) < names.index("Build, or publish a candidate that is already built?")
    # the release page is still built from the annotation, and checked again there
    assert "release_notes.py body" in _step("release", "Release page")["run"]


def test_plan_asks_the_helper_about_the_commit_that_is_checked_out():
    step = _step("plan", "Build, or publish a candidate that is already built?")
    assert step["id"] == "plan" and step["env"] == {"GH_TOKEN": "${{ github.token }}"}
    assert """python packaging/candidate.py plan --sha "$(git rev-parse 'HEAD^{commit}')\"""" in step["run"]
    assert JOBS["plan"]["outputs"] == {
        "path": "${{ steps.plan.outputs.path }}",
        "candidate_run_id": "${{ steps.plan.outputs.candidate_run_id }}",
        "sha": "${{ steps.plan.outputs.sha }}"}
    assert JOBS["plan"]["timeout-minutes"] <= 15


# ---- release: only in two states ---------------------------------------------

def _release_condition():
    """The release job's `if`, as a Python function of the contexts it reads."""
    text = JOBS["release"]["if"].strip()
    assert text.startswith("${{") and text.endswith("}}")
    expr = text[3:-2]
    expr = expr.replace("!cancelled()", " (not CANCELLED) ")
    expr = re.sub(r"needs\.([\w-]+)\.outputs\.(\w+)", r'N["\1"]["outputs"]["\2"]', expr)
    expr = re.sub(r"needs\.([\w-]+)\.result", r'N["\1"]["result"]', expr)
    expr = re.sub(r"github\.(\w+)", r'G["\1"]', expr)
    expr = expr.replace("&&", " and ").replace("||", " or ")
    expr = " ".join(expr.split())
    # nothing is left that this translation does not understand
    rest = re.sub(r"'[^']*'|N\[\"[\w-]+\"\]\[\"\w+\"\](\[\"\w+\"\])?|G\[\"\w+\"\]|\bnot CANCELLED\b|\band\b|\bor\b|[()!=]",
                  "", expr)
    assert rest.strip() == "", rest
    assert "always()" not in text and "success()" not in text and "failure()" not in text
    return lambda cancelled, github, needs: bool(
        eval(expr, {"__builtins__": {}}, {"CANCELLED": cancelled, "G": github, "N": needs}))  # noqa: S307


RESULTS = ("success", "failure", "cancelled", "skipped")


def test_the_release_job_runs_in_exactly_two_states():
    """Every combination of: cancelled or not, event, ref, plan's result and
    answer, and each build's result. The job has a status function in its
    `if` (it must run although its builds were skipped), so nothing is
    implied -- each of these must be refused by the expression itself."""
    should_release = _release_condition()
    allowed = []
    for cancelled, event, ref_type, plan_result, path, run_id in itertools.product(
            (False, True), ("push", "workflow_dispatch"), ("tag", "branch"), RESULTS,
            ("build", "candidate", ""), ("", "51299801450")):
        for builds in itertools.product(RESULTS, repeat=3):
            needs = {"plan": {"result": plan_result,
                              "outputs": {"path": path, "candidate_run_id": run_id}}}
            needs.update({name: {"result": result} for name, result in zip(BUILDS, builds)})
            if should_release(cancelled, {"event_name": event, "ref_type": ref_type}, needs):
                allowed.append((cancelled, event, ref_type, plan_result, path, run_id, builds))
    built = (False, "push", "tag", "success", "build")
    assert sorted(allowed) == sorted([
        # everything was built by this run, and every build succeeded
        (*built, "", ("success",) * 3),
        (*built, "51299801450", ("success",) * 3),     # (plan never says this; harmless)
        # a verified candidate, and no build ran
        (False, "push", "tag", "success", "candidate", "51299801450", ("skipped",) * 3),
    ])


def test_a_manual_run_on_a_tag_does_not_publish():
    """`gh workflow run release.yml --ref v0.2.28` has ref_type "tag"."""
    should_release = _release_condition()
    needs = {"plan": {"result": "success", "outputs": {"path": "build", "candidate_run_id": ""}},
             **{name: {"result": "success"} for name in BUILDS}}
    assert should_release(False, {"event_name": "push", "ref_type": "tag"}, needs)
    assert not should_release(False, {"event_name": "workflow_dispatch", "ref_type": "tag"}, needs)


def test_only_the_release_job_can_publish():
    for name in ("release.yml", "macos.yml", "test.yml"):
        jobs = _load(name)["jobs"]
        for job_name, job in jobs.items():
            text = str(job.get("steps", ""))
            publishes = "softprops/action-gh-release" in text or "gh release edit" in text \
                or "gh release create" in text or "gh release upload" in text
            assert publishes == ((name, job_name) == ("release.yml", "release")), (name, job_name)
            if (name, job_name) != ("release.yml", "release"):
                assert job.get("permissions", {}).get("contents") != "write"


def test_nothing_can_cancel_a_release():
    """A concurrency group with cancel-in-progress would let a second run
    stop a release between its uploads."""
    for name in ("release.yml", "macos.yml"):
        data = _load(name)
        assert "concurrency" not in data
        assert all("concurrency" not in job for job in data["jobs"].values())
    # the one group that does cancel is the test workflow's own
    assert _load("test.yml")["concurrency"] == {"group": "test-${{ github.ref }}",
                                                "cancel-in-progress": True}


def test_the_release_job_downloads_from_one_place_and_verifies_it():
    steps = JOBS["release"]["steps"]
    downloads = [s for s in steps if s.get("uses", "").startswith("actions/download-artifact@")]
    assert len(downloads) == 2
    own, other = downloads
    assert own["if"] == "needs.plan.outputs.path == 'build'"
    assert other["if"] == "needs.plan.outputs.path == 'candidate'"
    for step in downloads:
        assert step["with"]["pattern"] == "LM_LabelingTool-*" and step["with"]["path"] == "artifacts"
        assert "merge-multiple" not in step["with"]
    assert "run-id" not in own["with"]
    assert other["with"]["run-id"] == "${{ needs.plan.outputs.candidate_run_id }}"
    assert other["with"]["github-token"] == "${{ github.token }}"

    names = [s.get("name") for s in steps]
    verify = _step("release", "Verify the packages against this tag")
    assert "if" not in verify                                     # on both paths
    assert verify["env"] == {"LT_COMMIT": "${{ needs.plan.outputs.sha }}"}
    assert 'python packaging/candidate.py verify artifacts "$GITHUB_REF_NAME" "$LT_COMMIT"' in verify["run"]
    position = names.index(verify["name"])
    assert steps.index(other) < position < names.index("Merge every platform's assets and checksums into one release")
    # and the gates that were there before are all still there, in order
    order = ["Merge every platform's assets and checksums into one release", "Verify the merged checksums",
             "Assert all five release assets, and their checksums, are present", "Release page",
             "Upload release assets to a draft", "Publish the release"]
    assert [n for n in names if n in order] == order
    assert names[-2:] == order[-2:]
    for step in steps[position:]:
        assert "if" not in step, step.get("name")


def test_the_builds_are_what_they_were():
    """The candidate path adds a job in front and a condition; it must not
    touch what is built: the spec, the locks and the builder image decide
    the runtime id."""
    linux = "\n".join(s.get("run", "") for s in JOBS["build-linux"]["steps"])
    windows = "\n".join(s.get("run", "") for s in JOBS["build-windows"]["steps"])
    assert "lt-linux-builder bash packaging/ci/linux-build.sh" in linux
    assert "pyinstaller --noconfirm --log-level WARN packaging/labeling_tool.spec" in windows
    assert '"-c", "packaging/build-lock.txt"' in windows
    for script in (linux, windows):
        assert "reuse_full.py plan" in script and "packaging/update_zip.py" in script
    assert JOBS["build-macos"]["uses"] == "./.github/workflows/macos.yml"
    assert JOBS["build-macos"]["with"] == {"version": "${{ inputs.version }}"}


# ---- test.yml ----------------------------------------------------------------

TEST = _load("test.yml")


def test_the_suite_runs_for_main_and_by_hand_but_not_for_documentation():
    assert set(TEST["on"]) == {"push", "workflow_dispatch"}
    push = TEST["on"]["push"]
    assert push["branches"] == ["main"] and "tags" not in push
    assert set(push["paths-ignore"]) == {"**/*.md", "docs/**"}
    assert TEST["permissions"] == {"contents": "read"}


def test_three_platforms_run_side_by_side():
    jobs = TEST["jobs"]
    assert {name: job["runs-on"] for name, job in jobs.items()} == {
        "windows": "windows-latest", "linux": "ubuntu-22.04", "macos": "macos-15"}
    for job in jobs.values():
        assert "needs" not in job and "if" not in job
        assert 0 < job["timeout-minutes"] <= 45
        python = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/setup-python@"))["with"]
        assert python["python-version"] == "3.12.10" and python["cache"] == "pip"


def test_each_platform_installs_its_own_lock_and_caches_by_it():
    locks = {"windows": "packaging/build-lock.txt", "linux": "packaging/build-lock-linux.txt",
             "macos": "packaging/build-lock-macos-arm64.txt"}
    for name, lock in locks.items():
        job = TEST["jobs"][name]
        assert (REPO / lock).is_file()
        python = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/setup-python@"))["with"]
        assert lock in python["cache-dependency-path"].split()
        runs = "\n".join(s.get("run", "") for s in job["steps"])
        if name == "macos":
            # the script installs from the lock itself (and only from it)
            assert "bash packaging/ci/macos-build.sh --tests-only" in runs
        else:
            assert "packaging/build-constraints.txt" in runs and f'"{lock}"' in runs.replace(f"-c {lock}", f'"{lock}"')
            assert "requirements-dev.txt" in runs
    # nothing is installed that is not pinned
    code = _code("test.yml")
    for line in code.splitlines():
        if "pip install" in line or '"install"' in line:
            assert "build-constraints.txt" in line, line


def test_windows_and_linux_run_every_file_in_its_own_process():
    for name in ("windows", "linux"):
        runs = "\n".join(s.get("run", "") for s in TEST["jobs"][name]["steps"])
        assert "python packaging/ci/test_each_file.py" in runs
        assert "-m pytest" not in runs
    assert (REPO / "packaging" / "ci" / "test_each_file.py").is_file()


def test_windows_tests_get_a_real_full_size_screen():
    """The runner's 1024 x 768 is smaller than the labeling window, and on
    Windows the tests use the real platform plugin (conftest.py)."""
    job = TEST["jobs"]["windows"]
    assert "QT_QPA_PLATFORM" not in job.get("env", {})
    tests = next(s for s in job["steps"] if s.get("name") == "Tests")["run"]
    assert tests.index("Set-DisplayResolution -Width 1920 -Height 1080 -Force") \
        < tests.index("python packaging/ci/test_each_file.py")
    # a failing native command does not fail a pwsh step by itself
    assert "if ($LASTEXITCODE -ne 0) { throw" in tests
    assert TEST["jobs"]["linux"]["env"]["QT_QPA_PLATFORM"] == "offscreen"


def test_the_mac_tests_on_main_are_the_releases_own():
    mine = next(s for s in TEST["jobs"]["macos"]["steps"] if "run" in s)
    theirs = next(s for s in _load("macos.yml")["jobs"]["test-macos"]["steps"] if "run" in s)
    assert mine["run"] == theirs["run"] == "bash packaging/ci/macos-build.sh --tests-only"
    assert TEST["jobs"]["macos"]["runs-on"] == "macos-15"


def test_the_test_workflow_builds_and_publishes_nothing():
    code = _code("test.yml")
    for word in ("pyinstaller", "PyInstaller", "ISCC", "deb.py build", "gh release", "softprops",
                 "contents: write", "packages: write", "secrets.", "--skip-tests"):
        assert word not in code, word
    for action in re.findall(r"uses: (\S+)", code):
        assert f"uses: {action}" in _text("release.yml"), action


# ---- rehearsals: the jobs' own scripts, on stand-ins --------------------------
# A manual run never reaches the release job, and a tag publishes. So the
# scripts of `plan` and `release` are run here exactly as written in the
# workflow, with a stand-in `gh` and stand-in packages: what only GitHub can
# show is then the plumbing between the steps, not the steps.

rehearsal = pytest.mark.skipif(
    os.name == "nt" or shutil.which("bash") is None or shutil.which("sha256sum") is None,
    reason="runs the workflow's bash steps with GNU tools")

FAKE_GH = """#!/bin/bash
# gh api <path>: answers from files, as GitHub answered for this repository.
echo "$*" >> "$FAKE_GH_LOG"
[ -z "${FAKE_GH_FAILS:-}" ] || { echo "gh: HTTP 502" >&2; exit 1; }
case "$2" in
    */actions/workflows/release.yml/runs*) cat "$FAKE_GH_DIR/runs.json" ;;
    */actions/runs/*/artifacts*) cat "$FAKE_GH_DIR/artifacts.json" ;;
    *) echo "unexpected: $*" >&2; exit 1 ;;
esac
"""


def _bin(tmp_path) -> Path:
    """`python` as the workflow calls it, and the stand-in gh."""
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "python").symlink_to(sys.executable)
    (folder / "gh").write_text(FAKE_GH, encoding="utf-8")
    (folder / "gh").chmod(0o755)
    return folder


def _rehearse_plan(tmp_path, artifacts_version="0.2.28", conclusion="success", **env):
    import datetime as dt
    import json
    sha = subprocess.run(["git", "rev-parse", "HEAD^{commit}"], cwd=REPO, capture_output=True,
                         text=True, check=True).stdout.strip()
    repo = "CYHooo/labeling-tool"
    soon = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    run = {"id": 777, "head_sha": sha, "path": ".github/workflows/release.yml",
           "event": "workflow_dispatch", "status": "completed", "conclusion": conclusion,
           "repository": {"full_name": repo}, "head_repository": {"full_name": repo}}
    artifacts = [{"name": n, "expired": False, "size_in_bytes": 5, "expires_at": soon,
                  "workflow_run": {"id": 777, "head_sha": sha, "repository_id": 1, "head_repository_id": 1}}
                 for n in candidate.artifact_names(artifacts_version).values()]
    (tmp_path / "runs.json").write_text(json.dumps({"total_count": 1, "workflow_runs": [run]}))
    (tmp_path / "artifacts.json").write_text(json.dumps({"total_count": 3, "artifacts": artifacts}))
    out, log = tmp_path / "output", tmp_path / "gh.log"
    base = {**os.environ, "PATH": f"{_bin(tmp_path)}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_EVENT_NAME": "push", "GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v0.2.28",
            "GITHUB_REPOSITORY": repo, "GITHUB_OUTPUT": str(out), "LT_INPUT_VERSION": "",
            "GH_TOKEN": "stand-in", "FAKE_GH_DIR": str(tmp_path), "FAKE_GH_LOG": str(log)}
    base.update(env)
    script = _step("plan", "Build, or publish a candidate that is already built?")["run"]
    result = subprocess.run(["bash", "-e", "-c", script], cwd=REPO, capture_output=True, text=True,
                            env=base, timeout=60)
    plan = dict(line.split("=", 1) for line in out.read_text().splitlines()) if out.exists() else {}
    asked = log.read_text().splitlines() if log.exists() else []
    return result, plan, asked, sha


@rehearsal
def test_rehearsal_a_tag_with_a_green_candidate_plans_to_publish_it(tmp_path):
    result, plan, asked, sha = _rehearse_plan(tmp_path)
    assert result.returncode == 0, result.stderr
    assert plan == {"path": "candidate", "candidate_run_id": "777", "sha": sha, "version": "0.2.28"}
    assert len(asked) == 2 and f"head_sha={sha}" in asked[0] and "/actions/runs/777/artifacts" in asked[1]


@rehearsal
@pytest.mark.parametrize("changes", [
    {"artifacts_version": "0.2.27"}, {"conclusion": "failure"}, {"FAKE_GH_FAILS": "1"},
    {"PATH": "/usr/bin:/bin"},      # no gh at all... and no `python`: see below
])
def test_rehearsal_every_doubt_plans_a_full_build(tmp_path, changes):
    if "PATH" in changes:
        # gh missing from the runner: python still there
        folder = tmp_path / "only-python"
        folder.mkdir()
        (folder / "python").symlink_to(sys.executable)
        git = Path(shutil.which("git")).parent
        changes = {"PATH": f"{folder}{os.pathsep}{git}{os.pathsep}/usr/bin{os.pathsep}/bin"}
        if shutil.which("gh", path=changes["PATH"]):
            pytest.skip("gh is installed in a system folder here")
    result, plan, asked, sha = _rehearse_plan(tmp_path, **changes)
    assert result.returncode == 0, result.stderr
    assert plan == {"path": "build", "candidate_run_id": "", "sha": sha, "version": "0.2.28"}
    assert "full build" in result.stdout


@rehearsal
def test_rehearsal_a_candidate_run_itself_never_looks_and_always_builds(tmp_path):
    result, plan, asked, sha = _rehearse_plan(
        tmp_path, GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF_TYPE="branch",
        GITHUB_REF_NAME="main", LT_INPUT_VERSION="0.2.28")
    assert result.returncode == 0 and plan["path"] == "build" and plan["version"] == "0.2.28"
    assert asked == []
    (tmp_path / "bad").mkdir()
    bad, plan, asked, sha = _rehearse_plan(
        tmp_path / "bad", GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF_TYPE="branch",
        GITHUB_REF_NAME="main", LT_INPUT_VERSION="0.2.28-rc1")
    assert bad.returncode != 0 and plan == {} and "digits and dots" in bad.stderr


RELEASE_SCRIPTS = ["Verify the packages against this tag",
                   "Merge every platform's assets and checksums into one release",
                   "Verify the merged checksums",
                   "Assert all five release assets, and their checksums, are present"]


def _rehearse_release(tmp_path, built_version="0.2.28", built_commit=None, without=None, spoil=None):
    """The release job from after its download to before the release page,
    on what either download step would have left in artifacts/."""
    import hashlib
    import json
    import zipfile
    from labeling_tool.update import checker as c
    sha = "81aa715b0b863c0a579d45253b68079b0d1229dc"
    commit = built_commit or sha[:7]
    work = tmp_path / "work"
    (work / "packaging").mkdir(parents=True)
    # the checkout: the helper and the package it imports
    shutil.copy2(REPO / "packaging" / "candidate.py", work / "packaging")
    (work / "labeling_tool").symlink_to(REPO / "labeling_tool")
    v = built_version
    layout = {
        f"LM_LabelingTool-v{v}": [c.full_asset_name(v, c.WINDOWS), c.update_asset_name(v, "r758a519d", c.WINDOWS)],
        f"LM_LabelingTool-Linux-v{v}": [c.full_asset_name(v, c.LINUX), c.update_asset_name(v, "r613256c7", c.LINUX)],
        f"LM_LabelingTool-macos-arm64-v{v}": [c.full_asset_name(v, c.MAC_ARM)],
    }
    for folder, names in layout.items():
        if without and without in folder:
            continue
        path = work / "artifacts" / folder
        path.mkdir(parents=True)
        # Windows writes its checksum file with CRLF line ends
        eol = "\r\n" if folder == f"LM_LabelingTool-v{v}" else "\n"
        lines = []
        for name in names:
            if name.endswith(".zip"):
                runtime = name.split("-")[2]
                with zipfile.ZipFile(path / name, "w") as z:
                    z.writestr("manifest.json", json.dumps({"version": v, "runtime": runtime, "files": {}}))
                    z.writestr("build-info.json", json.dumps(
                        {"version": v, "variant": "full", "runtime": runtime, "commit": commit}))
            else:
                (path / name).write_bytes(name.encode())
            lines.append(f"{hashlib.sha256((path / name).read_bytes()).hexdigest()}  {name}{eol}")
        (path / "SHA256SUMS.txt").write_bytes("".join(lines).encode())
    if spoil:
        spoil(work / "artifacts")
    env = {**os.environ, "PATH": f"{_bin(tmp_path)}{os.pathsep}{os.environ['PATH']}",
           "GITHUB_REF_NAME": "v0.2.28", "LT_COMMIT": sha}
    for name in RELEASE_SCRIPTS:
        result = subprocess.run(["bash", "-e", "-c", _step("release", name)["run"]], cwd=work,
                                capture_output=True, text=True, env=env, timeout=60)
        if result.returncode != 0:
            return name, result.stderr, work
    return None, result.stdout, work


@rehearsal
def test_rehearsal_complete_packages_of_the_tag_reach_the_release_page(tmp_path):
    """Both paths end here: this run's artifacts or the candidate's."""
    from labeling_tool.update import checker as c
    stopped, output, work = _rehearse_release(tmp_path)
    assert stopped is None, output
    assert "all five release assets and their checksums are present" in output
    assert sorted(p.name for p in (work / "out").iterdir()) == sorted([
        c.full_asset_name("0.2.28", c.WINDOWS), c.update_asset_name("0.2.28", "r758a519d", c.WINDOWS),
        c.full_asset_name("0.2.28", c.LINUX), c.update_asset_name("0.2.28", "r613256c7", c.LINUX),
        c.full_asset_name("0.2.28", c.MAC_ARM), "SHA256SUMS.txt"])
    sums = (work / "out" / "SHA256SUMS.txt").read_bytes()
    assert sums.count(b"\n") == 5 and b"\r" not in sums


@rehearsal
@pytest.mark.parametrize("problem", [
    {"built_version": "0.2.27"},                    # a candidate of the previous version
    {"built_commit": "0dcc2a2"},                    # built before the last commit
    {"without": "macos"}, {"without": "Linux"}, {"without": "LM_LabelingTool-v"},
])
def test_rehearsal_anything_else_stops_at_the_first_gate(tmp_path, problem):
    stopped, output, work = _rehearse_release(tmp_path, **problem)
    assert stopped == "Verify the packages against this tag", (stopped, output)
    assert "are not a release of v0.2.28" in output
    assert not (work / "out").exists()


@rehearsal
def test_rehearsal_a_damaged_download_stops_at_the_first_gate(tmp_path):
    def truncate(artifacts):
        dmg = next(artifacts.glob("*macos*/*.dmg"))
        dmg.write_bytes(b"half")
    stopped, output, work = _rehearse_release(tmp_path, spoil=truncate)
    assert stopped == "Verify the packages against this tag" and "does not match its checksum" in output


def test_fresh_installers_skip_both_reuse_steps_and_nothing_else():
    """A re-shipped installer holds the previous version's app: a test
    package built that way would show the old screens."""
    yaml = pytest.importorskip("yaml")
    text = (REPO / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    triggers = data[True] if True in data else data["on"]
    given = triggers["workflow_dispatch"]["inputs"]["fresh_installers"]
    assert given["type"] == "boolean" and given["default"] is False      # a tag has no inputs: reuse
    steps = [s for job in data["jobs"].values() for s in job.get("steps", [])
             if "fresh_installers" in str(s.get("if", ""))]
    assert sorted(s["name"] for s in steps) == [
        "Reuse the previous deb if the runtime is unchanged",
        "Reuse the previous full installer if the runtime is unchanged"]
    assert {s["if"] for s in steps} == {"${{ !inputs.fresh_installers }}"}
