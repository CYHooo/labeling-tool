"""packaging/ci/macos-build.sh run from start to finish, off macOS.

The real tools are replaced by stand-ins on PATH (uname, codesign, hdiutil,
ditto, screencapture, shasum) and a stand-in Python that fakes venv, pip,
PyInstaller and pytest but runs the script's own `-c` snippets and
macho_audit.py for real. So this says nothing about whether macOS accepts
the bundle -- only a macOS runner can -- and everything about the script's
own logic: the order of the steps, the names it writes, what stops the build
and what is only reported, and that nothing changes the .app once signed
(the stand-in codesign seals the bundle's contents and compares on verify).

A first run on a hosted runner costs 20-30 minutes; a typo in a step that
only runs after PyInstaller should not be found there.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(
    os.name == "nt" or sys.platform == "darwin" or shutil.which("bash") is None,
    reason="replaces macOS tools with stand-ins; on a Mac the real build covers this")

UNAME = """#!/bin/bash
case "$1" in -s) echo Darwin ;; -m) echo "$LT_FAKE_ARCH" ;; *) echo Darwin ;; esac
"""

# sign: record a digest of every file outside _CodeSignature; verify: compare.
CODESIGN = """#!/bin/bash
echo "codesign $*" >> "$FAKE_LOG"
app="${@: -1}"
seal() { (cd "$app" && find . -type f ! -path './Contents/_CodeSignature/*' -exec sha256sum {} + | sort | sha256sum); }
case " $* " in
    *" --force "*) mkdir -p "$app/Contents/_CodeSignature"; seal > "$app/Contents/_CodeSignature/seal" ;;
    *" --verify "*)
        [ "$(seal)" = "$(cat "$app/Contents/_CodeSignature/seal")" ] || { echo "$app: a sealed resource is missing or invalid" >&2; exit 1; } ;;
esac
"""

# create: a tar of the source folder; attach: unpack it at the mount point.
HDIUTIL = """#!/bin/bash
echo "hdiutil $*" >> "$FAKE_LOG"
cmd="$1"; shift
case "$cmd" in
    create)
        while [ $# -gt 1 ]; do [ "$1" = "-srcfolder" ] && src="$2"; shift; done
        tar -cf "$1" -C "$src" . ;;
    attach)
        while [ $# -gt 1 ]; do [ "$1" = "-mountpoint" ] && mnt="$2"; shift; done
        tar -xf "$1" -C "$mnt" && chmod -R a-w "$mnt"/*.app ;;
    detach) chmod -R u+w "$1" && rm -rf "${1:?}"/* ;;
esac
"""

DITTO = """#!/bin/bash
cp -a "$1" "$2"
"""

SCREENCAPTURE = """#!/bin/bash
printf 'PNG' > "${@: -1}"
"""

SHASUM = """#!/bin/bash
shift 2
exec sha256sum "$@"
"""

# The packaged app: --selftest writes the report the real one writes;
# without arguments it is the window, open until it is closed.
FAKE_APP = """#!/bin/bash
case "${1:-}" in
    --selftest=*)
        home="$HOME/Library/Application Support/lm-labeling-tool"
        mkdir -p "$home"
        printf 'selftest variant=%s home=%s\\nRESULT: PASS\\n' "${1#--selftest=}" "$home" > "$home/selftest.log"
        exit "${FAKE_SELFTEST_CODE:-0}" ;;
esac
echo "window opened (QT_QPA_PLATFORM=${QT_QPA_PLATFORM:-unset})"
[ -z "${FAKE_LAUNCH_DIES:-}" ] || exit 3
exec sleep 300
"""

FAKE_PYTHON = """#!/bin/bash
echo "python $*" >> "$FAKE_LOG"
case "$1 $2" in
    "-m venv")
        mkdir -p "$3/bin" && cp "$0" "$3/bin/python"; exit 0 ;;
    "-m pip")
        case "$3" in
            download)
                while [ $# -gt 1 ]; do
                    [ "$1" = "--dest" ] && dest="$2"
                    [ "$1" = "-r" ] && lock="$2"
                    shift
                done
                mkdir -p "$dest"
                grep -E '^[A-Za-z0-9._-]+==' "$lock" | while IFS= read -r pin; do
                    case "$pin" in
                        iopath==*|antlr4-python3-runtime==*) : > "$dest/${pin/==/-}.tar.gz" ;;
                        *) : > "$dest/${pin/==/-}-cp312-cp312-macosx_${FAKE_WHEEL_MACOS:-11}_0_$LT_FAKE_ARCH.whl" ;;
                    esac
                done ;;
            freeze) echo "fake==1.0" ;;
        esac
        exit 0 ;;
    "-m PyInstaller")
        app="dist/LM_LabelingTool.app/Contents"
        mkdir -p "$app/MacOS" "$app/Resources" "$app/Frameworks" dist/LM_LabelingTool
        cp "$FAKE_BIN/fake-app" "$app/MacOS/LM_LabelingTool"
        echo "variant=$LT_VARIANT version=$LT_VERSION" > "$app/Resources/spec-env.txt"
        "$REAL_PYTHON" "$FAKE_BIN/make_macho.py" "$app/Frameworks/libfake.dylib" "$LT_FAKE_ARCH" "${FAKE_MINOS:-11}"
        exit 0 ;;
    "-m pytest")
        echo "pytest $*"; exit "${FAKE_PYTEST_CODE:-0}" ;;
esac
PYTHONPATH="$FAKE_BIN/site" exec "$REAL_PYTHON" "$@"
"""

# The script's own snippets ask which platform this is; answer "a Mac".
# urllib.request is imported first: on darwin it wants a module Linux lacks.
SITECUSTOMIZE = """import os, platform, sys, tempfile, urllib.request
platform.machine = lambda: os.environ["LT_FAKE_ARCH"]
sys.platform = "darwin"
"""

MAKE_MACHO = """import struct, sys
path, arch, minos = sys.argv[1], sys.argv[2], int(sys.argv[3])
cpu = {"arm64": 0x0100000C, "x86_64": 0x01000007}[arch]
command = struct.pack("<6I", 0x32, 24, 1, minos << 16, 15 << 16, 0)
open(path, "wb").write(struct.pack("<8I", 0xFEEDFACF, cpu, 0, 6, 1, len(command), 0, 0) + command)
"""


def _dry_run(tmp_path, arch, **fake):
    """Copy the script into a scratch repo whose tools are stand-ins and run
    it. Returns (CompletedProcess, scratch repo, call log lines)."""
    repo, bin_dir, home = tmp_path / "repo", tmp_path / "bin", tmp_path / "home"
    (repo / "packaging" / "ci").mkdir(parents=True)
    (bin_dir / "site").mkdir(parents=True)
    home.mkdir()
    shutil.copy2(REPO / "packaging" / "ci" / "macos-build.sh", repo / "packaging" / "ci")
    for name in ("build-lock-macos-arm64.txt", "build-lock-macos-x86_64.txt", "macho_audit.py"):
        shutil.copy2(REPO / "packaging" / name, repo / "packaging")
    # the script's snippets import the real checker and build-info reader
    (repo / "labeling_tool").symlink_to(REPO / "labeling_tool")
    for name, body in (("uname", UNAME), ("codesign", CODESIGN), ("hdiutil", HDIUTIL),
                       ("ditto", DITTO), ("screencapture", SCREENCAPTURE), ("shasum", SHASUM),
                       ("fake-app", FAKE_APP), ("fake-python", FAKE_PYTHON)):
        path = bin_dir / name
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)
    (bin_dir / "site" / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    (bin_dir / "make_macho.py").write_text(MAKE_MACHO, encoding="utf-8")
    log = tmp_path / "calls.log"
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("LT_", "FAKE_", "GITHUB_", "RUNNER_")) and k != "QT_QPA_PLATFORM"}
    env.update(PATH=f"{bin_dir}{os.pathsep}{env['PATH']}", HOME=str(home),
               LT_VERSION="dev-abc1234", LT_COMMIT="abc1234", LT_WORK=str(tmp_path / "work"),
               LT_PYTHON=str(bin_dir / "fake-python"), LT_FAKE_ARCH=arch,
               LT_LAUNCH_SECONDS="1", LT_KILL_GRACE="0.1",
               FAKE_BIN=str(bin_dir), FAKE_LOG=str(log), REAL_PYTHON=sys.executable,
               # set in the caller's shell on purpose: the launch must drop it
               QT_QPA_PLATFORM="offscreen")
    env.update({k: str(v) for k, v in fake.items()})
    result = subprocess.run(["bash", str(repo / "packaging" / "ci" / "macos-build.sh")],
                            capture_output=True, text=True, timeout=90, env=env)
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, repo, calls


def _in_order(calls, *needles):
    positions = []
    for needle in needles:
        hits = [i for i, line in enumerate(calls) if needle in line]
        assert hits, f"never called: {needle}\n" + "\n".join(calls)
        positions.append(hits[0])
    assert positions == sorted(positions), list(zip(needles, positions))


def test_an_apple_silicon_build_runs_through_and_writes_the_package(tmp_path):
    result, repo, calls = _dry_run(tmp_path, "arm64")
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    assert "all checks passed" in result.stdout

    # exactly the two files a release needs, under the name the updater asks for
    dmg = repo / "out" / "LM_LabelingTool-vdev-abc1234-macos-arm64.dmg"
    assert sorted(p.name for p in (repo / "out").iterdir()) == [dmg.name, "SHA256SUMS.txt"]
    from labeling_tool.update import checker
    sums = checker.parse_sha256sums((repo / "out" / "SHA256SUMS.txt").read_text(encoding="utf-8"))
    assert sums == {dmg.name: hashlib.sha256(dmg.read_bytes()).hexdigest()}

    # in the dmg: the app, the Applications link, and build info inside the seal
    with tarfile.open(dmg) as tar:
        names = tar.getnames()
        assert tar.getmember("./Applications").linkname == "/Applications"
        info = json.load(tar.extractfile("./LM_LabelingTool.app/Contents/Resources/build-info.json"))
        spec_env = tar.extractfile("./LM_LabelingTool.app/Contents/Resources/spec-env.txt").read().decode()
    assert info == {"version": "dev-abc1234", "variant": "full", "commit": "abc1234"}
    assert spec_env == "variant=full version=dev-abc1234\n"
    assert "./LM_LabelingTool.app/Contents/_CodeSignature/seal" in names

    _in_order(calls, "-m venv", "-m pip download", "-m pip install --no-index",
              "sam2.git@", "-m pip check", "-m PyInstaller", "codesign --force --deep -s -",
              "codesign --verify --deep --strict", "hdiutil create", "hdiutil attach -nobrowse -readonly",
              "hdiutil detach")
    assert sum("codesign --force" in c for c in calls) == 1
    # the built app, the built app again after it ran, the copy in the dmg,
    # and the update: the staged copy, then the installed result
    assert sum("codesign --verify" in c for c in calls) == 5
    assert "update round trip: replaced" in result.stdout
    assert any("codesign --verify" in c and c.endswith("/mnt/LM_LabelingTool.app") for c in calls)
    download = next(c for c in calls if "pip download" in c)
    assert "--platform macosx_13_0_arm64" in download and "build-lock-macos-arm64.txt" in download
    pytest_call = next(c for c in calls if "-m pytest" in c)
    assert "tests labeling_tool/tests annotation_tool/tests" in pytest_call

    diag = {p.name for p in (repo / "diag").iterdir()}
    assert {"pytest-macos-arm64.log", "pip-freeze-macos-arm64.txt", "wheelhouse-macos-arm64.txt",
            "macho-audit-macos-arm64.txt", "sign-in-macos-arm64.png",
            "launch-macos-arm64.log"} <= diag
    # started with the real window system, not the caller's offscreen setting
    assert "QT_QPA_PLATFORM=unset" in (repo / "diag" / "launch-macos-arm64.log").read_text()
    assert "1 binaries checked for arm64" in (repo / "diag" / "macho-audit-macos-arm64.txt").read_text()
    # nothing left mounted or running
    assert not any((tmp_path / "work" / "mnt").iterdir())


def test_an_intel_build_is_production_and_late_failures_still_leave_a_dmg(tmp_path):
    """Failing tests, a binary for macOS 14 and a window that closes at once:
    each is reported and fails the run, after the package is written."""
    result, repo, calls = _dry_run(tmp_path, "x86_64", FAKE_PYTEST_CODE=1,
                                   FAKE_LAUNCH_DIES=1, FAKE_MINOS=14)
    assert result.returncode == 1, result.stdout[-3000:] + result.stderr[-3000:]
    dmg = repo / "out" / "LM_LabelingTool-vdev-abc1234-macos-x86_64.dmg"
    assert dmg.is_file() and (repo / "out" / "SHA256SUMS.txt").is_file()
    with tarfile.open(dmg) as tar:
        info = json.load(tar.extractfile("./LM_LabelingTool.app/Contents/Resources/build-info.json"))
    assert info["variant"] == "production"

    summary = result.stderr[result.stderr.index("The dmg was written, but:"):]
    assert "the test suite failed with exit code 1" in summary
    assert "did not stay open" in summary
    assert "needs macOS newer than 13.0" in summary
    assert "libfake.dylib: needs macOS 14.0.0" in result.stdout
    assert not (repo / "diag" / "sign-in-macos-x86_64.png").exists()

    assert not any("sam2" in c for c in calls), "production installs no few-shot stack"
    assert any("--selftest" not in c and "--platform macosx_13_0_x86_64" in c for c in calls)
    pytest_call = next(c for c in calls if "-m pytest" in c)
    assert "tests labeling_tool/tests -q" in pytest_call and "annotation_tool" not in pytest_call
    assert "--selftest=production" in result.stdout or "variant=production" in result.stdout


def test_a_failing_selftest_stops_the_build_without_a_checksum(tmp_path):
    result, repo, calls = _dry_run(tmp_path, "arm64", FAKE_SELFTEST_CODE=1)
    assert result.returncode == 1
    assert "selftest of dist/LM_LabelingTool.app failed with exit code 1" in result.stderr
    assert not (repo / "out" / "SHA256SUMS.txt").exists()
    assert not any("hdiutil attach" in c for c in calls)


def test_a_wheel_for_a_newer_macos_stops_the_build_before_anything_is_installed(tmp_path):
    result, repo, calls = _dry_run(tmp_path, "arm64", FAKE_WHEEL_MACOS=14)
    assert result.returncode == 1
    assert "is built for macOS 14, newer than 13.0" in result.stderr
    assert not any("pip install" in c or "PyInstaller" in c for c in calls)
