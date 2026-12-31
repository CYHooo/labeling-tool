#!/usr/bin/env bash
# Build, sign, test and package the macOS app, on and for Apple Silicon: one
# .app in one dmg. .github/workflows/macos.yml runs this on macos-15; it runs
# the same way on a developer's Mac.
# Design: docs/superpowers/specs/2026-12-22-macos-support-design.md.
#
# Run from anywhere:
#   LT_VERSION=dev-abc1234 LT_COMMIT=abc1234 bash packaging/ci/macos-build.sh
#
# That one command tests and packages, as it always did. The workflow runs
# the two halves as two jobs, each from the same locked environment:
#   bash packaging/ci/macos-build.sh --tests-only   the test suite, no package
#   bash packaging/ci/macos-build.sh --skip-tests   the package, no test suite
# so that a test that fails now and then (the suite shares a 3-core runner)
# is re-run alone in about three minutes, without building, signing and
# checking the package again, and without asking GitHub for a second Mac
# for longer than the tests take.
#
# Needs Python 3.12 (LT_PYTHON, default python3), Xcode's command line tools
# and network access. Writes:
#   out/LM_LabelingTool-v<version>-macos-<arch>.dmg   (checker.full_asset_name)
#   out/SHA256SUMS.txt
#   diag/   logs, the list of installed packages, a screenshot of the
#           sign-in window when the machine has a screen session
#
# Order, and why:
#   1. A clean venv holding exactly packaging/build-lock-macos-<arch>.txt.
#      The files are downloaded for macOS 14 first and installed from that
#      folder only: pip on a macOS 15 machine otherwise picks the newest
#      wheel it can run (scipy has one for macOS 14) and the app would no
#      longer start on the macOS 14 that Info.plist promises.
#   2. The test suite and PyInstaller, side by side (or only one of them,
#      see above).
#   3. build-info.json goes into Contents/Resources, THEN the bundle is
#      signed ad hoc. Nothing inside the .app may change after that: the
#      signature covers every file.
#   4. Selftest of the signed .app, while the dmg is being written and every
#      binary is checked for its architecture and minimum macOS.
#   5. The dmg is mounted read-only and the copy inside is verified, self-
#      tested and started once with a real window.
#
# A step that decides whether the package works at all (install, build,
# signature, selftest, dmg) stops the script. The rest -- the test suite,
# the binary audit, the launch -- are reported at the end and still fail
# the run, but only after the dmg is written, so a first build on a new
# platform can be tried on a real Mac while its test failures are looked at.
#
# Every wait is bounded (bounded / wait_bounded below): macOS has no
# `timeout` command, and a build that hangs says nothing until the job's
# own limit. Written for the bash 3.2 that macOS ships.
set -euo pipefail

# Info.plist's LSMinimumSystemVersion (packaging/labeling_tool.spec).
MIN_MACOS="14.0"
APP_NAME="LM_LabelingTool"
LAUNCH_SECONDS="${LT_LAUNCH_SECONDS:-30}"
# Between SIGTERM and SIGKILL when a bounded command is stopped.
KILL_GRACE="${LT_KILL_GRACE:-3}"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# Failures that do not stop the build; see the header.
PROBLEMS=""
# Things the EXIT trap has to undo.
MOUNT_POINT=""
TESTS_PID=""
# all: test and package. tests: --tests-only. package: --skip-tests.
MODE="all"

step() {
    if [ "${GITHUB_ACTIONS:-}" = "true" ]; then
        [ -z "${IN_GROUP:-}" ] || echo "::endgroup::"
        echo "::group::$1"
        IN_GROUP=1
    else
        printf '\n=== %s ===\n' "$1"
    fi
}

die() {
    echo "macos-build.sh: $1" >&2
    exit 1
}

note_problem() {
    echo "PROBLEM: $1" >&2
    PROBLEMS="${PROBLEMS}${1}"$'\n'
}

# True while the process exists and has not exited. `kill -0` alone also
# succeeds for a finished child that has not been waited for yet.
is_running() {
    local state
    state="$(ps -o state= -p "$1" 2>/dev/null)" || return 1
    case "$state" in
        ""|Z*) return 1 ;;
    esac
    return 0
}

# kill_tree <signal> <pid>: the process and everything it started, children
# first. pip, PyInstaller and the app all run their work in subprocesses.
kill_tree() {
    local sig="$1" pid="$2" child
    for child in $(pgrep -P "$pid" 2>/dev/null || true); do
        kill_tree "$sig" "$child"
    done
    kill "-$sig" "$pid" 2>/dev/null || true
}

# wait_bounded <seconds> <description> <pid>: the exit code of a background
# process, or 124 after killing it when it is still running at the limit.
wait_bounded() {
    local secs="$1" desc="$2" pid="$3" start="$SECONDS" code=0 polls=0
    while is_running "$pid"; do
        if [ $((SECONDS - start)) -ge "$secs" ]; then
            echo "TIMEOUT: $desc still running after ${secs}s; stopping it" >&2
            kill_tree TERM "$pid"
            sleep "$KILL_GRACE"
            kill_tree KILL "$pid"
            wait "$pid" 2>/dev/null || true
            return 124
        fi
        # Quick looks first, so a command that takes a moment costs a moment.
        polls=$((polls + 1))
        if [ "$polls" -le 20 ]; then sleep 0.05; else sleep 0.5; fi
    done
    wait "$pid" || code=$?
    return "$code"
}

# bounded <seconds> <description> <command...>: run with a wall-clock limit.
# A timeout is an ordinary failure (124) to the caller.
bounded() {
    local secs="$1" desc="$2"
    shift 2
    "$@" &
    wait_bounded "$secs" "$desc" "$!"
}

# check_wheelhouse <dir> <lock>: what pip downloaded is exactly the
# lock, as wheels that run on MIN_MACOS. Without --only-binary pip falls
# back to a source distribution when no wheel fits, and would then compile
# opencv or Qt on the runner instead of saying so.
check_wheelhouse() {
    local dir="$1" lock="$2" file name found=0 want
    local max_major="${MIN_MACOS%%.*}"
    for file in "$dir"/*; do
        [ -e "$file" ] || continue
        name="$(basename "$file")"
        found=$((found + 1))
        case "$name" in
            *.whl)
                if [[ "$name" =~ macosx_([0-9]+)_ ]] && [ "${BASH_REMATCH[1]}" -gt "$max_major" ]; then
                    echo "$name is built for macOS ${BASH_REMATCH[1]}, newer than $MIN_MACOS" >&2
                    return 1
                fi
                ;;
            *.tar.gz|*.zip)
                echo "$name: no wheel for macOS $MIN_MACOS, pip fell back to the source" >&2
                return 1
                ;;
            *)
                echo "unexpected file in the wheelhouse: $name" >&2
                return 1
                ;;
        esac
    done
    want="$(grep -cE '^[A-Za-z0-9._-]+==' "$lock")"
    if [ "$found" -ne "$want" ]; then
        echo "the lock pins $want packages, $found files were downloaded" >&2
        return 1
    fi
}

# run_selftest <app>: the app's own import-level smoke test. The
# windowed binary has no console; its report is in the user data folder.
run_selftest() {
    local app="$1" code=0
    local log="$HOME/Library/Application Support/lm-labeling-tool/selftest.log"
    rm -f "$log"
    bounded 300 "selftest of $app" "$app/Contents/MacOS/$APP_NAME" --selftest=full || code=$?
    if [ -f "$log" ]; then cat "$log"; else echo "selftest.log not found (early crash?)"; fi
    if [ "$code" -ne 0 ]; then
        echo "selftest of $app failed with exit code $code" >&2
        return 1
    fi
    if ! { grep -q "^selftest variant=full " "$log" && grep -q "^RESULT: PASS$" "$log"; }; then
        echo "selftest of $app exited 0 without a passing report" >&2
        return 1
    fi
}

verify_signature() {
    bounded 900 "codesign --verify of $1" codesign --verify --deep --strict --verbose=2 "$1"
}

# make_dmg <app> <dmg> <work dir>: the .app beside a link to /Applications.
make_dmg() {
    local app="$1" dmg="$2" stage="$3/dmg-stage" attempt
    rm -rf "$stage"
    mkdir -p "$stage"
    # ditto, not cp: it keeps the bundle's symlinks and extended attributes.
    ditto "$app" "$stage/$APP_NAME.app"
    ln -s /Applications "$stage/Applications"
    # hdiutil fails now and then with "Resource busy" on hosted runners.
    for attempt in 1 2 3; do
        if bounded 900 "hdiutil create" hdiutil create -volname "$APP_NAME" \
                -srcfolder "$stage" -fs HFS+ -format UDZO -ov "$dmg"; then
            return 0
        fi
        echo "hdiutil create failed (attempt $attempt of 3)" >&2
        sleep 5
    done
    return 1
}

# launch_and_capture <app> <screenshot> <log>: start the app the way a user
# does -- with the real window system, which --selftest (offscreen) never
# loads -- and require it to still be running after LAUNCH_SECONDS. The
# screenshot is best effort: a machine without a screen session has none.
launch_and_capture() {
    local app="$1" shot="$2" log="$3" pid alive=1
    env -u QT_QPA_PLATFORM "$app/Contents/MacOS/$APP_NAME" > "$log" 2>&1 &
    pid=$!
    sleep "$LAUNCH_SECONDS"
    is_running "$pid" || alive=0
    if [ "$alive" -eq 1 ]; then
        bounded 30 "screencapture" screencapture -x "$shot" \
            || echo "no screenshot (no screen session?)" >&2
    fi
    kill_tree TERM "$pid"
    sleep "$KILL_GRACE"
    kill_tree KILL "$pid"
    wait "$pid" 2>/dev/null || true
    [ "$alive" -eq 1 ]
}

# update_round_trip <app> <dmg> <version> <work dir>: the app's own updater
# (labeling_tool/update/mac.py) replaces a copy of the app from the dmg with
# the real hdiutil, ditto, codesign and rename calls; the unit tests only
# have stand-ins for those. Not covered: replacing an app in /Applications,
# where macOS may ask the user for permission.
update_round_trip() {
    local folder="$4/round-trip"
    mkdir -p "$folder"
    ditto "$1" "$folder/$APP_NAME.app" || return 1
    python -c 'import sys
from pathlib import Path
from labeling_tool.update import mac
dmg, bundle, version = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
old = bundle.stat().st_ino
exchanged = []
def exchange(a, b):
    exchanged.append(mac._exchange(a, b))
    return exchanged[-1]
mac.install_dmg(dmg, bundle, version, work_dir=bundle.parent, exchange=exchange)
assert mac.backup_path(bundle).stat().st_ino == old, "the old app is not the backup"
assert bundle.stat().st_ino != old, "the app was not replaced"
mac.cleanup(bundle)
left = sorted(p.name for p in bundle.parent.iterdir())
assert left == [bundle.name], left
print("update round trip: replaced", "in one atomic step" if exchanged[0] else "with two renames")' \
        "$2" "$folder/$APP_NAME.app" "$3" || return 1
    verify_signature "$folder/$APP_NAME.app"
}

# start_tests <python> <log>: the suite in the background, TESTS_PID set.
start_tests() {
    # -v names each test as it starts and a hung one ends the run: a killed
    # run prints no summary, and its log would not say what had failed.
    env QT_QPA_PLATFORM=offscreen "$1" -m pytest tests labeling_tool/tests -v --tb=short -p no:cacheprovider \
        -o faulthandler_timeout=120 -o faulthandler_exit_on_timeout=true > "$2" 2>&1 &
    TESTS_PID=$!
}

# collect_tests <log> <full|tail>: wait for the suite, show its log and
# return its exit code. "full" when the suite is all this run does.
collect_tests() {
    local log="$1" code=0
    wait_bounded 1800 "the test suite" "$TESTS_PID" || code=$?
    TESTS_PID=""
    if [ "$2" = "full" ]; then cat "$log"; else tail -n 60 "$log"; fi
    # Last, so the failures are what the log ends with.
    grep -E '(FAILED|ERROR) +\[' "$log" || true
    return "$code"
}

usage() {
    echo "usage: macos-build.sh [--tests-only | --skip-tests]" >&2
    exit 2
}

cleanup() {
    if [ -n "$TESTS_PID" ] && is_running "$TESTS_PID"; then
        kill_tree KILL "$TESTS_PID"
    fi
    if [ -n "$MOUNT_POINT" ]; then
        bounded 60 "hdiutil detach" hdiutil detach "$MOUNT_POINT" -force >/dev/null 2>&1 || true
    fi
    if [ -n "${IN_GROUP:-}" ] && [ "${GITHUB_ACTIONS:-}" = "true" ]; then echo "::endgroup::"; fi
}

main() {
    [ $# -le 1 ] || usage
    case "${1:-}" in
        "") MODE="all" ;;
        --tests-only) MODE="tests" ;;
        --skip-tests) MODE="package" ;;
        *) usage ;;
    esac
    if [ "$MODE" = "tests" ]; then
        # No package, so nothing is named or stamped.
        LT_VERSION="${LT_VERSION:-dev-tests}"
        LT_COMMIT="${LT_COMMIT:-tests}"
    fi
    : "${LT_VERSION:?set LT_VERSION (a tag like v0.2.24, or dev-<sha>)}"
    : "${LT_COMMIT:?set LT_COMMIT (short commit id)}"
    [ "$(uname -s)" = "Darwin" ] || die "this script builds on macOS only"
    cd "$REPO_ROOT"

    local arch
    case "$(uname -m)" in
        arm64) arch="arm64" ;;
        x86_64) die "Intel Macs are not supported (dropped after v0.2.24)" ;;
        *) die "unsupported architecture: $(uname -m)" ;;
    esac
    local platform_id="macos-$arch"
    local version="${LT_VERSION#v}"
    local lock="packaging/build-lock-macos-$arch.txt"
    local python="${LT_PYTHON:-python3}"
    local work="${LT_WORK:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/lt-macos-build}"
    local venv="$work/venv" wheels="$work/wheelhouse"
    local out="$REPO_ROOT/out" diag="$REPO_ROOT/diag"
    local app="dist/$APP_NAME.app"
    case "$work" in
        /*/*) ;;
        *) die "LT_WORK must be an absolute path below some directory, not '$work' (it is deleted first)" ;;
    esac
    trap cleanup EXIT

    step "Clean build environment ($platform_id, $LT_VERSION)"
    "$python" -c 'import platform, sys
want = sys.argv[1]
if sys.version_info[:2] != (3, 12):
    sys.exit("Python 3.12 is required, found " + platform.python_version())
if platform.machine() != want:
    sys.exit("this Python runs as " + platform.machine() + " on a " + want + " machine (Rosetta?)")
print("Python", platform.python_version(), platform.machine(), "on macOS", platform.mac_ver()[0])' "$arch"
    if [ "$MODE" = "tests" ]; then
        # A package built earlier stays where it is.
        rm -rf "$work" "$diag"
        mkdir -p "$work" "$diag"
    else
        rm -rf "$work" "$out" "$diag" build "dist/$APP_NAME" "$app"
        mkdir -p "$work" "$out" "$diag"
    fi
    # A fresh venv, never the machine's own site-packages: anything extra
    # there would be bundled by PyInstaller.
    bounded 300 "python -m venv" "$python" -m venv "$venv"
    local py="$venv/bin/python"
    export PATH="$venv/bin:$PATH" PIP_DISABLE_PIP_VERSION_CHECK=1

    step "Download the locked packages as macOS $MIN_MACOS wheels"
    # --no-deps: the lock already lists every package, and with a platform
    # given pip insists on it. What came down is checked right after.
    bounded 1200 "pip download" "$py" -m pip download --no-deps --dest "$wheels" \
        --python-version 3.12 --platform "macosx_${MIN_MACOS/./_}_$arch" -r "$lock"
    check_wheelhouse "$wheels" "$lock"
    ls "$wheels" > "$diag/wheelhouse-$platform_id.txt"

    step "Install from the lock, and nothing else"
    bounded 1500 "pip install" "$py" -m pip install --no-index --find-links "$wheels" \
        --no-deps -r "$lock"
    # Installed without the resolver, so let pip say whether the lock is a
    # complete set for this platform.
    bounded 300 "pip check" "$py" -m pip check
    "$py" -m pip freeze > "$diag/pip-freeze-$platform_id.txt"

    if [ "$MODE" = "tests" ]; then
        step "Test suite"
        start_tests "$py" "$diag/pytest-$platform_id.log"
        local only_code=0
        collect_tests "$diag/pytest-$platform_id.log" full || only_code=$?
        step "Summary"
        if [ "$only_code" -ne 0 ]; then
            echo "the test suite failed with exit code $only_code (diag/pytest-$platform_id.log)" >&2
            exit 1
        fi
        echo "the test suite passed"
        return 0
    fi

    local dmg_name
    dmg_name="$("$py" -c 'import sys
from labeling_tool.update import checker
version, platform_id = sys.argv[1:]
if checker.current_platform() != platform_id:
    sys.exit(f"the app would call this machine {checker.current_platform()}, the build says {platform_id}")
print(checker.full_asset_name(version, platform_id))' "$version" "$platform_id")"
    local dmg="$out/$dmg_name"
    echo "package: $dmg_name"

    if [ "$MODE" = "all" ]; then
        step "Test suite (in the background) and PyInstaller"
        start_tests "$py" "$diag/pytest-$platform_id.log"
    else
        step "PyInstaller"
    fi
    # The spec puts the version into Info.plist.
    export LT_VERSION
    bounded 2400 "PyInstaller" \
        "$py" -m PyInstaller --noconfirm --log-level WARN packaging/labeling_tool.spec
    [ -x "$app/Contents/MacOS/$APP_NAME" ] || die "PyInstaller wrote no $app"

    step "Build info, then the signature"
    # Before signing: the signature seals every file in the bundle. In
    # Contents/Resources, where app_paths.build_info_dir() looks; codesign
    # treats whatever sits in Contents/MacOS as code.
    "$py" -c 'import json, sys
path, version, commit = sys.argv[1:]
with open(path, "w", encoding="utf-8") as fh:
    json.dump({"version": version, "variant": "full", "commit": commit}, fh)' \
        "$app/Contents/Resources/build-info.json" "$version" "$LT_COMMIT"
    cat "$app/Contents/Resources/build-info.json"; echo
    # Ad hoc ("-"): there is no Developer ID. It is what lets the app run at
    # all on Apple Silicon; the first-open prompt stays (see the README).
    bounded 1800 "codesign" codesign --force --deep -s - "$app"
    verify_signature "$app"
    "$py" -c 'import sys
from pathlib import Path
from labeling_tool.update.version import read_build_info
resources, version = sys.argv[1:]
info = read_build_info(Path(resources))
if (info.version, info.variant) != (version, "full"):
    sys.exit(f"the app would read {info} from its build-info.json")
print("build info reads back as", info)' "$app/Contents/Resources" "$version"

    step "Selftest of the .app, while the dmg is written and the binaries are checked"
    make_dmg "$app" "$dmg" "$work" > "$diag/hdiutil-$platform_id.log" 2>&1 &
    local dmg_pid=$!
    "$py" packaging/macho_audit.py "$app" --max-macos "$MIN_MACOS" --arch "$arch" \
        > "$diag/macho-audit-$platform_id.txt" 2>&1 &
    local audit_pid=$!
    run_selftest "$app"
    if ! wait_bounded 300 "binary audit" "$audit_pid"; then
        note_problem "a binary in the .app is for another architecture or needs macOS newer than $MIN_MACOS (diag/macho-audit-$platform_id.txt)"
    fi
    tail -n 20 "$diag/macho-audit-$platform_id.txt"
    if ! wait_bounded 3000 "writing the dmg" "$dmg_pid"; then
        cat "$diag/hdiutil-$platform_id.log"
        die "hdiutil could not write $dmg"
    fi
    # Running the app must leave its own bundle untouched.
    verify_signature "$app"

    step "Mount the dmg and test the copy inside"
    MOUNT_POINT="$work/mnt"
    mkdir -p "$MOUNT_POINT"
    bounded 300 "hdiutil attach" hdiutil attach -nobrowse -readonly \
        -mountpoint "$MOUNT_POINT" "$dmg"
    local copy="$MOUNT_POINT/$APP_NAME.app"
    [ -d "$copy" ] || die "the dmg has no $APP_NAME.app"
    [ "$(readlink "$MOUNT_POINT/Applications")" = "/Applications" ] \
        || die "the dmg has no link to /Applications"
    verify_signature "$copy"
    run_selftest "$copy"
    if ! launch_and_capture "$copy" "$diag/sign-in-$platform_id.png" "$diag/launch-$platform_id.log"; then
        note_problem "the app did not stay open for ${LAUNCH_SECONDS}s when started with a window (diag/launch-$platform_id.log)"
    fi
    cat "$diag/launch-$platform_id.log" || true
    cp "$HOME/Library/Application Support/lm-labeling-tool/app.log" "$diag/app-$platform_id.log" 2>/dev/null || true
    bounded 120 "hdiutil detach" hdiutil detach "$MOUNT_POINT" \
        || bounded 120 "hdiutil detach -force" hdiutil detach "$MOUNT_POINT" -force
    MOUNT_POINT=""

    step "Update round trip: the updater replaces a copy from this dmg"
    if ! bounded 900 "update round trip" update_round_trip "$app" "$dmg" "$version" "$work"; then
        note_problem "the app's own updater could not replace a copy of the app from the dmg"
    elif ! run_selftest "$work/round-trip/$APP_NAME.app"; then
        note_problem "the app does not work after replacing itself from the dmg"
    fi

    step "Checksums"
    # The updater refuses a download it cannot verify against this file.
    (cd "$out" && shasum -a 256 "$dmg_name" > SHA256SUMS.txt && shasum -a 256 -c SHA256SUMS.txt)
    cat "$out/SHA256SUMS.txt"
    ls -l "$out"
    # Tells the workflow there is a package to upload, also when a check
    # reported below fails the run.
    [ -z "${GITHUB_ENV:-}" ] || echo "LT_DMG_READY=1" >> "$GITHUB_ENV"

    if [ "$MODE" = "all" ]; then
        step "Test suite result"
        local tests_code=0
        collect_tests "$diag/pytest-$platform_id.log" tail || tests_code=$?
        if [ "$tests_code" -ne 0 ]; then
            note_problem "the test suite failed with exit code $tests_code (diag/pytest-$platform_id.log)"
        fi
    fi

    step "Summary"
    echo "$dmg_name: $(du -h "$dmg" | cut -f1), .app $(du -sh "$app" | cut -f1)"
    if [ -n "$PROBLEMS" ]; then
        printf 'The dmg was written, but:\n%s' "$PROBLEMS" >&2
        exit 1
    fi
    if [ "$MODE" = "package" ]; then
        # Not "all checks": whoever reads this must not take it for a tested build.
        echo "all packaging checks passed; the test suite was not run (--skip-tests)"
    else
        echo "all checks passed"
    fi
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
