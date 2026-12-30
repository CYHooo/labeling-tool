"""Build once, publish that build: which path a tag takes.

A manual run of release.yml with `version` (say 0.2.28) is a release
candidate: built under the release's version and compression, published
nowhere, its packages kept as workflow artifacts for 7 days. When the tag
v0.2.28 is then pushed on the SAME commit, the tag's run publishes those
packages instead of building them a second time -- so everything slow or
out of our hands (above all GitHub having no free Apple Silicon machine,
which cost v0.2.26 three re-runs) is waited out before the tag exists.

A tag publishes to every user, so the choice is one-sided. The candidate is
used only when all of this is proven:
  * the run belongs to this repository's release.yml and was started by hand
    (workflow_dispatch needs write access; a fork's run is never listed here);
  * it is of the tag's commit, completed, and green;
  * the three package artifacts carry the tag's version in their names (only
    a tag or the `version` input gives them that name, and both compress as
    a release), belong to that run and commit, and do not expire before the
    release job has fetched them.
Anything else -- no such run, a doubt, an answer of an unexpected shape, an
API error -- is a full build, which is what a tag did before candidates
existed. After the download, `verify` checks the files themselves against
the tag: names, checksums, and the version and commit written into each
update zip at build time.

Called by .github/workflows/release.yml:
    python packaging/candidate.py plan --sha <commit>
    python packaging/candidate.py verify <artifacts dir> <version> <commit>
The decision lives here and not in the workflow's shell so that it is
unit-tested (labeling_tool/tests/test_release_candidate.py).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from labeling_tool.update import checker  # noqa: E402

WORKFLOW_FILE = "release.yml"
WORKFLOW_PATH = f".github/workflows/{WORKFLOW_FILE}"

# What the user types, and a tag without its "v": digits and dots only. It
# becomes a file name, a deb Version and a Windows version resource.
_VERSION = re.compile(r"[0-9]+(\.[0-9]+)*")
_RUNTIME = re.compile(r"r[0-9a-f]{8}")
_SHA = re.compile(r"[0-9a-f]{40}")

# An artifact must outlive the release job that downloads it: that job
# starts within a minute of this check and takes about two.
MIN_LIFETIME = dt.timedelta(hours=1)
# One page of the API. More green manual runs of one commit, or more
# artifacts in one run, than this is not something we produce.
PAGE = 100

PATH_BUILD = "build"
PATH_CANDIDATE = "candidate"

Fetch = Callable[[str], object]


def artifact_names(version: str) -> dict[str, str]:
    """platform -> the workflow artifact holding its packages. These are the
    upload-artifact names in release.yml and macos.yml with LT_VERSION
    "v<version>" (a test holds the two together); the release job publishes
    every file in every artifact named LM_LabelingTool-*."""
    return {
        checker.WINDOWS: f"LM_LabelingTool-v{version}",
        checker.LINUX: f"LM_LabelingTool-Linux-v{version}",
        checker.MAC_ARM: f"LM_LabelingTool-{checker.MAC_ARM}-v{version}",
    }


def requested_version(ref_type: str, ref_name: str, given: str) -> str | None:
    """The release version this run builds, without the "v": the tag's, or
    the `version` typed into a manual run. None for a plain test build
    (dev-<sha>). ValueError for anything that is not digits and dots."""
    given = given or ""
    tag_version = None
    if ref_type == "tag":
        if not ref_name.startswith("v") or not _VERSION.fullmatch(ref_name[1:]):
            raise ValueError(f"tag {ref_name!r} is not v<digits and dots> (e.g. v0.2.28)")
        tag_version = ref_name[1:]
    if given == "":
        return tag_version
    if not _VERSION.fullmatch(given):
        raise ValueError(f"version {given!r} must be digits and dots only (e.g. 0.2.28)")
    if tag_version is not None and tag_version != given:
        raise ValueError(f"version {given!r} was asked for on the tag {ref_name!r}")
    return given


def gh_api(path: str) -> object:
    """GET one REST path with the gh CLI (GH_TOKEN in the environment).
    Raises on every failure; find_candidate turns that into a full build."""
    done = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise RuntimeError(f"gh api {path}: {(done.stderr or '').strip()[:300]}")
    return json.loads(done.stdout)


def _run_problem(run: dict, repo: str, sha: str) -> str | None:
    """Why this run cannot be the candidate, or None. GitHub was asked to
    filter by commit, event and status already; each is checked again, so a
    filter that was ignored cannot put another commit's packages under the tag."""
    names = [(run.get(key) or {}).get("full_name") if isinstance(run.get(key), dict) else None
             for key in ("repository", "head_repository")]
    if names != [repo, repo]:
        return f"belongs to another repository ({names})"
    # "path" may carry "@<ref>" after the file name.
    if str(run.get("path") or "").split("@")[0] != WORKFLOW_PATH:
        return f"is a run of another workflow ({run.get('path')})"
    if run.get("event") != "workflow_dispatch":
        return f"was not started by hand (event {run.get('event')})"
    if run.get("head_sha") != sha:
        return f"is of another commit ({run.get('head_sha')})"
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        return f"did not succeed ({run.get('status')}/{run.get('conclusion')})"
    return None


def _parse_time(text: object) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


def _artifacts_problem(listing: object, run_id: int, sha: str, version: str,
                       now: dt.datetime) -> str | None:
    """Why this run's artifacts cannot be published, or None."""
    if not isinstance(listing, dict) or not isinstance(listing.get("artifacts"), list):
        return "its artifact list has an unexpected shape"
    artifacts = [a for a in listing["artifacts"] if isinstance(a, dict)]
    if listing.get("total_count") != len(listing["artifacts"]):
        return "its artifact list did not fit one page"
    for name in artifact_names(version).values():
        found = [a for a in artifacts if a.get("name") == name]
        if not found:
            return f"artifact {name} is missing"
        if len(found) > 1:
            return f"more than one artifact is named {name}"
        artifact = found[0]
        if artifact.get("expired") is not False:
            return f"artifact {name} has expired"
        if not isinstance(artifact.get("size_in_bytes"), int) or artifact["size_in_bytes"] <= 0:
            return f"artifact {name} is empty"
        expires = _parse_time(artifact.get("expires_at"))
        if expires is None or expires.tzinfo is None or expires - now < MIN_LIFETIME:
            return f"artifact {name} expires too soon or at no readable time ({artifact.get('expires_at')})"
        origin = artifact.get("workflow_run")
        if not isinstance(origin, dict) or origin.get("id") != run_id:
            return f"artifact {name} belongs to another run"
        if origin.get("head_sha") != sha:
            return f"artifact {name} is of another commit"
        if origin.get("repository_id") is None or origin.get("repository_id") != origin.get("head_repository_id"):
            return f"artifact {name} comes from another repository"
    wanted = set(artifact_names(version).values())
    extra = [a.get("name") for a in artifacts
             if str(a.get("name")).startswith("LM_LabelingTool-") and a.get("name") not in wanted]
    if extra:       # the release job downloads by this prefix, and verify refuses them
        return f"it has packages of something else ({extra[0]})"
    return None


def find_candidate(fetch: Fetch, repo: str, sha: str, version: str,
                   now: dt.datetime) -> tuple[int | None, list[str]]:
    """(run id of the candidate to publish, or None for a full build; what
    was found, for the job log). Never raises: an error is a full build."""
    log: list[str] = []
    try:
        listing = fetch(f"repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs"
                        f"?head_sha={sha}&event=workflow_dispatch&status=success&per_page={PAGE}")
        if not isinstance(listing, dict) or not isinstance(listing.get("workflow_runs"), list):
            return None, ["the list of runs has an unexpected shape: full build"]
        runs = [r for r in listing["workflow_runs"] if isinstance(r, dict) and isinstance(r.get("id"), int)]
        if not runs:
            return None, [f"no green manual run of {WORKFLOW_FILE} for commit {sha}: full build"]
        # Newest first: after a rebuild of the same commit, the last one.
        for run in sorted(runs, key=lambda r: r["id"], reverse=True):
            problem = _run_problem(run, repo, sha)
            if problem is None:
                problem = _artifacts_problem(
                    fetch(f"repos/{repo}/actions/runs/{run['id']}/artifacts?per_page={PAGE}"),
                    run["id"], sha, version, now)
            if problem is None:
                log.append(f"run {run['id']} is a green candidate of v{version} at {sha}: publishing its packages")
                return run["id"], log
            log.append(f"run {run['id']} {problem}")
        log.append("no usable candidate: full build")
        return None, log
    except Exception as exc:  # noqa: BLE001 -- every doubt is a full build
        log.append(f"could not ask GitHub ({type(exc).__name__}: {exc}): full build")
        return None, log


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _zip_problems(path: Path, version: str, runtime: str, sha: str) -> list[str]:
    """An update zip carries what it was built as: manifest.json (version,
    runtime) and the app's build-info.json (version, runtime, commit)."""
    try:
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read("manifest.json").decode("utf-8-sig"))
            info = json.loads(z.read("build-info.json").decode("utf-8-sig"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        return [f"{path.name}: cannot read its manifest and build info ({exc})"]
    problems = []
    for what, data in (("manifest", manifest), ("build info", info)):
        if data.get("version") != version:
            problems.append(f"{path.name}: its {what} says version {data.get('version')}, not {version}")
        if data.get("runtime") != runtime:
            problems.append(f"{path.name}: its {what} says runtime {data.get('runtime')}, not {runtime}")
    commit = str(info.get("commit") or "")
    if len(commit) < 7 or not sha.startswith(commit):
        problems.append(f"{path.name}: built from commit {commit or '?'}, the tag is at {sha[:7]}")
    return problems


def verify_artifacts(root: Path, version: str, sha: str) -> list[str]:
    """Everything wrong with the downloaded artifacts as a release of
    `version` built from commit `sha`; empty when they can be published.

    root/<artifact name>/<files> is how actions/download-artifact leaves
    them. Exactly the three artifacts, each with exactly its packages and
    their SHA256SUMS.txt: the release job publishes every file it finds."""
    root = Path(root)
    if not root.is_dir():
        return [f"{root}: nothing was downloaded"]
    wanted = artifact_names(version)
    problems = [f"unexpected artifact {p.name}" for p in sorted(root.iterdir())
                if p.name not in wanted.values()]
    for platform, folder_name in wanted.items():
        folder = root / folder_name
        if not folder.is_dir():
            problems.append(f"artifact {folder_name} was not downloaded")
            continue
        files = {p.name: p for p in folder.iterdir()}
        expected = {checker.full_asset_name(version, platform), checker.SUMS_ASSET}
        zips = {}
        if platform in (checker.WINDOWS, checker.LINUX):
            # The runtime id is part of the name and not known in advance.
            pattern = re.compile(
                re.escape(checker.update_asset_name(version, "<RT>", platform)).replace(
                    re.escape("<RT>"), f"({_RUNTIME.pattern})"))
            zips = {n: m.group(1) for n in files if (m := pattern.fullmatch(n))}
            if len(zips) != 1:
                problems.append(f"{folder_name}: {len(zips)} update zips for v{version}, expected one")
            expected |= set(zips)
        problems += [f"{folder_name}: no file named {n}" for n in sorted(expected - set(files))]
        problems += [f"{folder_name}: unexpected file {n}" for n in sorted(set(files) - expected)]
        sums = {}
        if checker.SUMS_ASSET in files:
            # PowerShell ends the Windows lines in CRLF.
            sums = checker.parse_sha256sums(
                files[checker.SUMS_ASSET].read_text(encoding="utf-8").replace("\r", ""))
        for name in sorted((expected & set(files)) - {checker.SUMS_ASSET}):
            if name not in sums:
                problems.append(f"{folder_name}: {name} has no checksum line")
            elif _sha256(files[name]) != sums[name].lower():
                problems.append(f"{folder_name}: {name} does not match its checksum")
            elif name in zips:
                problems += [f"{folder_name}: {p}" for p in _zip_problems(files[name], version, zips[name], sha)]
    return problems


def _plan(args: list[str], env: dict, fetch: Fetch, now: dt.datetime) -> int:
    if len(args) != 2 or args[0] != "--sha" or not _SHA.fullmatch(args[1]):
        print("usage: candidate.py plan --sha <full commit id>", file=sys.stderr)
        return 2
    sha = args[1]
    try:
        version = requested_version(env.get("GITHUB_REF_TYPE", ""), env.get("GITHUB_REF_NAME", ""),
                                    env.get("LT_INPUT_VERSION", ""))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    run_id = None
    # Only a pushed tag publishes, so only a pushed tag looks. A manual run
    # always builds: it is how a candidate comes to exist.
    if env.get("GITHUB_EVENT_NAME") == "push" and env.get("GITHUB_REF_TYPE") == "tag" and version:
        run_id, log = find_candidate(fetch, env.get("GITHUB_REPOSITORY", ""), sha, version, now)
        print("\n".join(log))
    elif version:
        print(f"release candidate v{version} at {sha}: building, publishing nothing")
    else:
        print(f"test build of {sha}: building, publishing nothing")
    outputs = {"path": PATH_CANDIDATE if run_id else PATH_BUILD,
               "candidate_run_id": str(run_id or ""), "sha": sha, "version": version or ""}
    text = "".join(f"{key}={value}\n" for key, value in outputs.items())
    print(text, end="")
    if env.get("GITHUB_OUTPUT"):
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(text)
    return 0


def _verify(args: list[str]) -> int:
    if len(args) != 3 or not _SHA.fullmatch(args[2]):
        print("usage: candidate.py verify <artifacts dir> <version> <full commit id>", file=sys.stderr)
        return 2
    version = args[1][1:] if args[1].startswith("v") else args[1]
    problems = verify_artifacts(Path(args[0]), version, args[2])
    if problems:
        print("these packages are not a release of v" + version + " from " + args[2][:7] + ":\n  "
              + "\n  ".join(problems), file=sys.stderr)
        return 1
    print(f"the downloaded packages are v{version}, built from {args[2][:7]}, and match their checksums")
    return 0


def main(argv: list[str] | None = None, env: dict | None = None, fetch: Fetch = gh_api,
         now: dt.datetime | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["plan"]:
        return _plan(args[1:], dict(os.environ) if env is None else env, fetch,
                     now or dt.datetime.now(dt.timezone.utc))
    if args[:1] == ["verify"]:
        return _verify(args[1:])
    print("usage: candidate.py plan --sha <commit> | verify <artifacts dir> <version> <commit>",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
