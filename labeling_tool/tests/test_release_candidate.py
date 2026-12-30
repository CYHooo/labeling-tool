"""Which path a tag takes: publish a candidate that is already built, or
build everything (packaging/candidate.py).

A tag publishes to every user, so the rule under test is one-sided: a
candidate is used only when everything about it is proven, and every doubt
-- another commit, another version, a failed run, an expired or missing
artifact, a run that is not a manual run of this repository, an API error --
ends in the full build a tag always did.

The JSON below has the shape GitHub's REST API returned for this repository
(`actions/workflows/release.yml/runs` and `actions/runs/<id>/artifacts`),
cut down to the fields that are read.
"""
import datetime as dt
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))
import candidate  # noqa: E402

from labeling_tool.update import checker  # noqa: E402

REPO = "CYHooo/labeling-tool"
SHA = "81aa715b0b863c0a579d45253b68079b0d1229dc"
OTHER_SHA = "0dcc2a2000000000000000000000000000000000"
VERSION = "0.2.28"
RUN_ID = 51299801450
NOW = dt.datetime(2026, 12, 30, 8, 0, 0, tzinfo=dt.timezone.utc)


def _run(**changes) -> dict:
    run = {
        "id": RUN_ID, "name": "release", "head_branch": "main", "head_sha": SHA,
        "path": ".github/workflows/release.yml", "run_number": 52, "run_attempt": 1,
        "event": "workflow_dispatch", "status": "completed", "conclusion": "success",
        "created_at": "2026-12-29T08:26:00Z",
        "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
    }
    run.update(changes)
    return run


def _artifact(name, run_id=RUN_ID, sha=SHA, **changes) -> dict:
    artifact = {
        "id": abs(hash(name)) % 10**9, "name": name, "size_in_bytes": 408400448,
        "expired": False, "created_at": "2026-12-29T08:40:00Z",
        "expires_at": "2027-01-05T08:40:00Z",
        "workflow_run": {"id": run_id, "repository_id": 1271036500,
                         "head_repository_id": 1271036500, "head_branch": "main",
                         "head_sha": sha},
    }
    artifact.update(changes)
    return artifact


def _artifacts(version=VERSION, drop=None, **changes) -> dict:
    """A candidate run's artifacts: the three packages and the diagnostics."""
    names = [f"LM_LabelingTool-v{version}", f"LM_LabelingTool-Linux-v{version}",
             f"LM_LabelingTool-macos-arm64-v{version}",
             f"runtime-manifest-v{version}", f"runtime-manifest-linux-v{version}",
             f"macos-diag-macos-arm64-v{version}"]
    found = [_artifact(n, **(changes if n.startswith("LM_LabelingTool-macos") else {}))
             for n in names if n != drop]
    return {"total_count": len(found), "artifacts": found}


class Api:
    """Stands in for `gh api`: answers by path, records what was asked."""

    def __init__(self, runs, artifacts=None, fail_on=None):
        self.runs = runs
        self.artifacts = artifacts or {}
        self.fail_on = fail_on
        self.asked = []

    def __call__(self, path):
        self.asked.append(path)
        if self.fail_on and self.fail_on in path:
            raise RuntimeError("gh: HTTP 502")
        if "/actions/workflows/release.yml/runs" in path:
            return {"total_count": len(self.runs), "workflow_runs": self.runs}
        run_id = int(path.split("/actions/runs/")[1].split("/")[0])
        return self.artifacts[run_id]


def _find(api):
    return candidate.find_candidate(api, REPO, SHA, VERSION, NOW)


# ---- the decision ------------------------------------------------------------

def test_a_green_manual_run_of_the_same_commit_and_version_is_published():
    api = Api([_run()], {RUN_ID: _artifacts()})
    run_id, log = _find(api)
    assert run_id == RUN_ID
    # asked GitHub for exactly this commit's successful manual runs
    assert api.asked[0].startswith(f"repos/{REPO}/actions/workflows/release.yml/runs?")
    for want in (f"head_sha={SHA}", "event=workflow_dispatch", "status=success"):
        assert want in api.asked[0]
    assert any(str(RUN_ID) in line for line in log)


def test_no_manual_run_means_a_full_build():
    run_id, log = _find(Api([]))
    assert run_id is None and log


@pytest.mark.parametrize("changes, reason", [
    ({"head_sha": OTHER_SHA}, "another commit"),
    ({"conclusion": "failure"}, "did not succeed"),
    ({"conclusion": "cancelled"}, "did not succeed"),
    ({"status": "in_progress", "conclusion": None}, "did not succeed"),
    ({"event": "push"}, "not started by hand"),
    ({"event": "schedule"}, "not started by hand"),
    ({"head_repository": {"full_name": "someone/labeling-tool"}}, "another repository"),
    ({"repository": {"full_name": "someone/labeling-tool"}}, "another repository"),
    ({"head_repository": None}, "another repository"),
    ({"path": ".github/workflows/macos.yml"}, "another workflow"),
])
def test_a_run_that_is_not_this_commits_green_manual_run_is_never_used(changes, reason):
    """GitHub is asked to filter, and the answer is checked again: a filter
    it ignored must not put another commit's packages under this tag."""
    run_id, log = _find(Api([_run(**changes)], {RUN_ID: _artifacts()}))
    assert run_id is None
    assert any(reason in line for line in log), log


def test_a_candidate_of_another_version_is_never_used():
    run_id, log = _find(Api([_run()], {RUN_ID: _artifacts(version="0.2.27")}))
    assert run_id is None
    assert any("LM_LabelingTool-v0.2.28" in line and "missing" in line for line in log), log


def test_a_run_without_a_version_is_never_used():
    """A plain manual run names its artifacts dev-<sha>."""
    dev = {"total_count": 3, "artifacts": [
        _artifact("LM_LabelingTool-dev-81aa715"), _artifact("LM_LabelingTool-Linux-0.0.0-dev-81aa715"),
        _artifact("LM_LabelingTool-macos-arm64-dev-81aa715")]}
    assert _find(Api([_run()], {RUN_ID: dev}))[0] is None


@pytest.mark.parametrize("drop", [
    "LM_LabelingTool-v0.2.28", "LM_LabelingTool-Linux-v0.2.28", "LM_LabelingTool-macos-arm64-v0.2.28"])
def test_a_missing_artifact_means_a_full_build(drop):
    run_id, log = _find(Api([_run()], {RUN_ID: _artifacts(drop=drop)}))
    assert run_id is None
    assert any(drop in line and "missing" in line for line in log), log


@pytest.mark.parametrize("changes, reason", [
    ({"expired": True}, "expired"),
    ({"expires_at": "2026-12-30T07:59:00Z"}, "expires"),       # a minute ago
    ({"expires_at": "2026-12-30T08:20:00Z"}, "expires"),       # during the release job
    ({"expires_at": None}, "expires"),
    ({"expires_at": "soon"}, "expires"),
    ({"size_in_bytes": 0}, "empty"),
    ({"workflow_run": {"id": 1, "head_sha": SHA, "repository_id": 1, "head_repository_id": 1}},
     "another run"),
    ({"workflow_run": {"id": RUN_ID, "head_sha": OTHER_SHA, "repository_id": 1,
                       "head_repository_id": 1}}, "another commit"),
    ({"workflow_run": {"id": RUN_ID, "head_sha": SHA, "repository_id": 1,
                       "head_repository_id": 2}}, "another repository"),
])
def test_an_artifact_that_is_expired_or_not_this_runs_means_a_full_build(changes, reason):
    run_id, log = _find(Api([_run()], {RUN_ID: _artifacts(**changes)}))
    assert run_id is None
    assert any(reason in line for line in log), log


def test_packages_of_something_else_are_a_doubt():
    """They would be downloaded with the rest and stop the release job, on
    every re-run again."""
    listing = _artifacts()
    listing["artifacts"].append(_artifact("LM_LabelingTool-macos-x86_64-v" + VERSION))
    listing["total_count"] += 1
    run_id, log = _find(Api([_run()], {RUN_ID: listing}))
    assert run_id is None and any("something else" in line for line in log), log


def test_two_artifacts_of_one_name_are_a_doubt():
    listing = _artifacts()
    listing["artifacts"].append(_artifact("LM_LabelingTool-v0.2.28"))
    listing["total_count"] += 1
    assert _find(Api([_run()], {RUN_ID: listing}))[0] is None


def test_a_listing_that_did_not_fit_one_page_is_a_doubt():
    listing = _artifacts()
    listing["total_count"] = 250
    run_id, log = _find(Api([_run()], {RUN_ID: listing}))
    assert run_id is None and any("page" in line for line in log)


@pytest.mark.parametrize("fail_on", ["/workflows/release.yml/runs", "/artifacts"])
def test_an_api_error_means_a_full_build(fail_on):
    run_id, log = _find(Api([_run()], {RUN_ID: _artifacts()}, fail_on=fail_on))
    assert run_id is None
    assert any("HTTP 502" in line for line in log), log


@pytest.mark.parametrize("answer", [None, [], "rate limited", {"message": "Not Found"},
                                    {"workflow_runs": "x"}, {"workflow_runs": [None, 7, "run"]}])
def test_an_answer_of_another_shape_means_a_full_build(answer):
    assert candidate.find_candidate(lambda path: answer, REPO, SHA, VERSION, NOW)[0] is None


def test_the_newest_good_run_wins_and_a_bad_one_does_not_hide_it():
    older, newer, broken = RUN_ID, RUN_ID + 10, RUN_ID + 20
    api = Api([_run(id=older), _run(id=broken), _run(id=newer)],
              {older: {"total_count": 6, "artifacts": [dict(a, workflow_run=dict(a["workflow_run"], id=older))
                                                       for a in _artifacts()["artifacts"]]},
               newer: {"total_count": 6, "artifacts": [dict(a, workflow_run=dict(a["workflow_run"], id=newer))
                                                       for a in _artifacts()["artifacts"]]},
               broken: _artifacts(drop="LM_LabelingTool-v0.2.28")})
    assert _find(api)[0] == newer


# ---- which version a run builds ---------------------------------------------

@pytest.mark.parametrize("ref_type, ref_name, given, expected", [
    ("tag", "v0.2.28", "", "0.2.28"),
    ("branch", "main", "0.2.28", "0.2.28"),
    ("branch", "main", "", None),                 # a plain test build: dev-<sha>
    ("tag", "v0.2.28", "0.2.28", "0.2.28"),
    ("tag", "v1", "", "1"),
])
def test_the_version_is_the_tags_or_the_one_typed_in(ref_type, ref_name, given, expected):
    assert candidate.requested_version(ref_type, ref_name, given) == expected


@pytest.mark.parametrize("ref_type, ref_name, given", [
    ("tag", "v0.2.28-rc1", ""), ("tag", "0.2.28", ""), ("tag", "v0.2.", ""),
    ("branch", "main", "v0.2.28"), ("branch", "main", "0.2.28-rc1"), ("branch", "main", "0.2.28\n"),
    ("branch", "main", "0.2.28; rm -rf /"), ("branch", "main", ".2"), ("branch", "main", "0..2"),
    ("branch", "main", " "),
    ("tag", "v0.2.28", "0.2.29"),                 # two answers to one question
])
def test_anything_but_digits_and_dots_is_refused(ref_type, ref_name, given):
    with pytest.raises(ValueError):
        candidate.requested_version(ref_type, ref_name, given)


# ---- the plan a run writes for its other jobs --------------------------------

def _plan(tmp_path, api, **env):
    out = tmp_path / "output"
    base = {"GITHUB_EVENT_NAME": "push", "GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v0.2.28",
            "GITHUB_REPOSITORY": REPO, "GITHUB_OUTPUT": str(out), "LT_INPUT_VERSION": ""}
    base.update(env)
    code = candidate.main(["plan", "--sha", SHA], env=base, fetch=api, now=NOW)
    written = dict(line.split("=", 1) for line in out.read_text().splitlines()) if out.exists() else {}
    return code, written


def test_a_tag_with_a_candidate_plans_to_publish_it(tmp_path):
    code, plan = _plan(tmp_path, Api([_run()], {RUN_ID: _artifacts()}))
    assert code == 0
    assert plan == {"path": "candidate", "candidate_run_id": str(RUN_ID), "sha": SHA, "version": "0.2.28"}


def test_a_tag_without_a_candidate_plans_a_full_build(tmp_path):
    code, plan = _plan(tmp_path, Api([]))
    assert code == 0
    assert plan == {"path": "build", "candidate_run_id": "", "sha": SHA, "version": "0.2.28"}


def test_a_tag_plans_a_full_build_when_github_cannot_be_asked(tmp_path):
    code, plan = _plan(tmp_path, Api([_run()], fail_on="/runs"))
    assert code == 0 and plan["path"] == "build" and plan["candidate_run_id"] == ""


@pytest.mark.parametrize("env", [
    {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main"},
    {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main",
     "LT_INPUT_VERSION": "0.2.28"},
    # started by hand ON the tag: still a build, never a lookup
    {"GITHUB_EVENT_NAME": "workflow_dispatch"},
])
def test_a_manual_run_always_builds_and_never_looks_for_a_candidate(tmp_path, env):
    api = Api([_run()], {RUN_ID: _artifacts()})
    code, plan = _plan(tmp_path, api, **env)
    assert code == 0 and plan["path"] == "build" and plan["candidate_run_id"] == ""
    assert api.asked == []


@pytest.mark.parametrize("env", [
    {"GITHUB_REF_NAME": "v0.2.28-rc1"},
    {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main",
     "LT_INPUT_VERSION": "0.2.28 --draft=false"},
])
def test_a_bad_version_stops_the_run_before_anything_is_built(tmp_path, env):
    code, plan = _plan(tmp_path, Api([_run()], {RUN_ID: _artifacts()}), **env)
    assert code != 0 and "path" not in plan


def test_the_plan_needs_a_full_commit_id(tmp_path):
    out = tmp_path / "output"
    env = {"GITHUB_EVENT_NAME": "push", "GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v0.2.28",
           "GITHUB_REPOSITORY": REPO, "GITHUB_OUTPUT": str(out)}
    assert candidate.main(["plan", "--sha", "81aa715"], env=env, fetch=Api([]), now=NOW) != 0


def test_gh_failing_is_an_error_the_lookup_survives(monkeypatch):
    """The real fetch: `gh api` exiting non-zero, hanging or printing no JSON."""
    import subprocess

    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs.get("timeout"))
    monkeypatch.setattr(subprocess, "run", boom)
    assert candidate.find_candidate(candidate.gh_api, REPO, SHA, VERSION, NOW)[0] is None

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "HTTP 403"))
    run_id, log = candidate.find_candidate(candidate.gh_api, REPO, SHA, VERSION, NOW)
    assert run_id is None and any("403" in line for line in log)

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "<html>", ""))
    assert candidate.find_candidate(candidate.gh_api, REPO, SHA, VERSION, NOW)[0] is None


# ---- what was downloaded, against the tag ------------------------------------

RT_WIN, RT_LINUX = "r758a519d", "r613256c7"


def _update_zip(path, version, runtime, platform, commit, crlf=False):
    info = json.dumps({"version": version, "variant": "full", "runtime": runtime, "commit": commit})
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", json.dumps({"version": version, "runtime": runtime,
                                                "platform": platform, "files": {}}))
        # PowerShell's Set-Content ends the Windows file in CRLF
        z.writestr("build-info.json", info + ("\r\n" if crlf else ""))


def _downloaded(tmp_path, version=VERSION, commit=SHA[:7]):
    """artifacts/<artifact name>/<files>, as actions/download-artifact leaves them."""
    root = tmp_path / "artifacts"
    layout = {
        f"LM_LabelingTool-v{version}": [checker.full_asset_name(version, checker.WINDOWS),
                                        checker.update_asset_name(version, RT_WIN, checker.WINDOWS)],
        f"LM_LabelingTool-Linux-v{version}": [checker.full_asset_name(version, checker.LINUX),
                                              checker.update_asset_name(version, RT_LINUX, checker.LINUX)],
        f"LM_LabelingTool-macos-arm64-v{version}": [checker.full_asset_name(version, checker.MAC_ARM)],
    }
    for folder, names in layout.items():
        (root / folder).mkdir(parents=True)
        for name in names:
            path = root / folder / name
            if name.endswith(".zip"):
                windows = name.endswith("windows.zip")
                _update_zip(path, version, RT_WIN if windows else RT_LINUX,
                            checker.WINDOWS if windows else checker.LINUX, commit, crlf=windows)
            else:
                path.write_bytes(name.encode())
        _write_sums(root / folder, crlf="Linux" not in folder and "macos" not in folder)
    return root


def _write_sums(folder, crlf=False):
    eol = "\r\n" if crlf else "\n"
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}{eol}"
             for p in sorted(folder.iterdir()) if p.name != "SHA256SUMS.txt"]
    (folder / "SHA256SUMS.txt").write_bytes("".join(lines).encode())


def test_a_complete_download_of_the_tags_version_and_commit_passes(tmp_path):
    assert candidate.verify_artifacts(_downloaded(tmp_path), VERSION, SHA) == []


def test_verify_reads_the_version_with_or_without_the_v(tmp_path):
    root = _downloaded(tmp_path)
    assert candidate.main(["verify", str(root), "v" + VERSION, SHA]) == 0
    assert candidate.main(["verify", str(root), "0.2.29", SHA]) != 0


def test_packages_of_another_version_are_refused(tmp_path):
    problems = candidate.verify_artifacts(_downloaded(tmp_path, version="0.2.27"), VERSION, SHA)
    assert problems and any("LM_LabelingTool-v0.2.28" in p for p in problems)


def test_packages_of_another_commit_are_refused(tmp_path):
    problems = candidate.verify_artifacts(_downloaded(tmp_path, commit="0dcc2a2"), VERSION, SHA)
    assert len(problems) == 2 and all("commit" in p for p in problems), problems


def test_a_zip_that_says_another_version_inside_is_refused(tmp_path):
    root = _downloaded(tmp_path)
    folder = root / f"LM_LabelingTool-Linux-v{VERSION}"
    name = checker.update_asset_name(VERSION, RT_LINUX, checker.LINUX)
    _update_zip(folder / name, "0.2.27", RT_LINUX, checker.LINUX, SHA[:7])
    _write_sums(folder)
    problems = candidate.verify_artifacts(root, VERSION, SHA)
    assert problems and all("0.2.27" in p for p in problems), problems


def test_a_zip_named_for_another_runtime_than_it_holds_is_refused(tmp_path):
    root = _downloaded(tmp_path)
    folder = root / f"LM_LabelingTool-v{VERSION}"
    name = checker.update_asset_name(VERSION, RT_WIN, checker.WINDOWS)
    _update_zip(folder / name, VERSION, "r00000000", checker.WINDOWS, SHA[:7])
    _write_sums(folder, crlf=True)
    problems = candidate.verify_artifacts(root, VERSION, SHA)
    assert problems and any("runtime" in p for p in problems), problems


def test_a_file_that_does_not_match_its_checksum_is_refused(tmp_path):
    root = _downloaded(tmp_path)
    dmg = root / f"LM_LabelingTool-macos-arm64-v{VERSION}" / checker.full_asset_name(VERSION, checker.MAC_ARM)
    dmg.write_bytes(b"truncated")
    problems = candidate.verify_artifacts(root, VERSION, SHA)
    assert len(problems) == 1 and "checksum" in problems[0]


def test_a_file_without_a_checksum_line_is_refused(tmp_path):
    root = _downloaded(tmp_path)
    (root / f"LM_LabelingTool-Linux-v{VERSION}" / "SHA256SUMS.txt").write_text("")
    problems = candidate.verify_artifacts(root, VERSION, SHA)
    assert len(problems) == 2 and all("checksum" in p for p in problems), problems


@pytest.mark.parametrize("folder", ["LM_LabelingTool-v0.2.28", "LM_LabelingTool-Linux-v0.2.28",
                                    "LM_LabelingTool-macos-arm64-v0.2.28"])
def test_a_missing_platform_is_refused(tmp_path, folder):
    import shutil
    root = _downloaded(tmp_path)
    shutil.rmtree(root / folder)
    problems = candidate.verify_artifacts(root, VERSION, SHA)
    assert problems and any(folder in p for p in problems)


def test_anything_extra_is_refused(tmp_path):
    """Everything under artifacts/ is published: a stray folder or file
    would become a release asset."""
    root = _downloaded(tmp_path)
    (root / "LM_LabelingTool-macos-x86_64-v0.2.28").mkdir()
    assert any("unexpected" in p for p in candidate.verify_artifacts(root, VERSION, SHA))
    root2 = _downloaded(tmp_path / "second")
    (root2 / f"LM_LabelingTool-v{VERSION}" / "notes.txt").write_text("x")
    assert any("notes.txt" in p for p in candidate.verify_artifacts(root2, VERSION, SHA))


def test_a_missing_download_folder_is_refused(tmp_path):
    assert candidate.verify_artifacts(tmp_path / "nothing", VERSION, SHA)
    assert candidate.main(["verify", str(tmp_path / "nothing"), VERSION, SHA]) != 0


def test_unknown_arguments_fail():
    assert candidate.main([]) != 0
    assert candidate.main(["publish"]) != 0
