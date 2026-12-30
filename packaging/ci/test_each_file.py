"""Run the test suite with every test file in a process of its own.

    python packaging/ci/test_each_file.py [--jobs N] [--file-timeout S]
                                          [--test-timeout S] [folder ...]

.github/workflows/test.yml runs this on Windows and Ubuntu for every push to
main. Why one process per file:

  * On Windows the suite has only ever passed this way. In a single process
    a crash inside Qt ends the run part-way, and the files after it report
    nothing at all.
  * A file that hangs is ended and named here (--file-timeout), and a single
    hung test is ended and named by pytest itself (--test-timeout, its
    faulthandler limit), instead of the job sitting silent until GitHub's
    own limit and losing the log.
  * Several files run side by side, so the whole suite takes about two minutes on
    a hosted runner.

  * On Windows the tests use real windows, and only one window of the whole
    desktop has the keyboard: files that press keys run after the others, one
    at a time. Side by side they took the focus from each other, and a
    key now and then went nowhere.

Only failing files print their output; each also becomes an annotation on
the run's page, so the failure can be read without opening the log.
Exit code: 0 when every file passed, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

DEFAULT_FOLDERS = ("tests", "labeling_tool/tests")
# Hosted runners have 3 (macOS) or 4 cores.
DEFAULT_JOBS = 4
# One test: pytest dumps every thread's stack and exits.
DEFAULT_TEST_TIMEOUT = 120
# One file: the slowest takes well under a minute; this is for a process
# that no longer answers at all (a hang at import, a native dialog).
DEFAULT_FILE_TIMEOUT = 600


@dataclass
class Result:
    path: Path
    code: int
    output: str
    seconds: float
    timed_out: bool = False


def pytest_command(path: Path, test_timeout: int) -> list[str]:
    # -v: each test's name is printed when it starts, so the last name in
    # the output of a killed process is the test that was running.
    return [sys.executable, "-X", "faulthandler", "-m", "pytest", str(path), "-v",
            "-p", "no:cacheprovider", "--tb=short",
            "-o", f"faulthandler_timeout={test_timeout}",
            "-o", "faulthandler_exit_on_timeout=true"]


def is_alive(pid: int) -> bool:
    if os.name == "nt":
        done = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                              capture_output=True, text=True)
        return str(pid) in done.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # A finished child that nobody waited for still has a pid.
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return True


def kill_tree(proc: subprocess.Popen) -> None:
    """The process and everything it started: tests start the app, pip
    stand-ins and shell scripts, and a survivor would hold the job open."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)   # its own session, see run_file
        except OSError:
            pass
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()


def run_file(path: Path, file_timeout: int, test_timeout: int) -> Result:
    started = time.monotonic()
    # A file, not a pipe: a grandchild that outlives pytest would keep a
    # pipe open and the read would never end.
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(pytest_command(path, test_timeout), stdout=out,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=(os.name != "nt"))
        timed_out = False
        try:
            code = proc.wait(timeout=file_timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            kill_tree(proc)
            code = 124
        out.seek(0)
        text = out.read().decode("utf-8", errors="replace")
    return Result(path, code, text, time.monotonic() - started, timed_out)


def needs_keyboard(path: Path) -> bool:
    """It presses keys in a window (QTest.keyClick and the like)."""
    return "QTest.key" in path.read_text(encoding="utf-8")


def last_test(output: str) -> str:
    """The last test pytest -v named: the one running when the process ended."""
    names = re.findall(r"^(\S+::\S+)", output, re.M)
    return names[-1] if names else "(none: the file did not get as far as its first test)"


def _count(output: str, word: str) -> int:
    found = re.findall(rf"(\d+) {word}", output.splitlines()[-1] if output.strip() else "")
    return int(found[0]) if found else 0


def _annotate(result: Result, headline: str) -> None:
    """One annotation per failing file; %0A is a line break in a workflow command."""
    lines = [line[:230] for line in result.output.splitlines()
             if re.match(r"FAILED|ERROR|E  |Fatal Python error|Windows fatal|Timeout|  File .*labeling.tool", line)
             or re.search(r"::\S+ (FAILED|ERROR)", line)]
    text = "%0A".join([headline, *lines[:28], "last test started: " + last_test(result.output)[:200]])
    print(f"::error title={result.path.name}::{text}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folders", nargs="*", default=list(DEFAULT_FOLDERS))
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS)
    parser.add_argument("--file-timeout", type=int, default=DEFAULT_FILE_TIMEOUT)
    parser.add_argument("--test-timeout", type=int, default=DEFAULT_TEST_TIMEOUT)
    parser.add_argument("--keyboard-alone", action="store_true", default=os.name == "nt",
                        help="run files that press keys one at a time, after the others (the default on Windows)")
    args = parser.parse_args(argv)

    files = sorted(p for folder in args.folders for p in Path(folder).glob("test_*.py"))
    if not files:
        print(f"no test files in {args.folders}", file=sys.stderr)
        return 2
    on_github = os.environ.get("GITHUB_ACTIONS") == "true"
    passed = failed = 0
    bad: list[str] = []
    alone = [p for p in files if args.keyboard_alone and needs_keyboard(p)]
    together = [p for p in files if p not in alone]

    def results():
        with ThreadPoolExecutor(max(1, args.jobs)) as pool:
            yield from pool.map(lambda p: run_file(p, args.file_timeout, args.test_timeout), together)
        for path in alone:
            yield run_file(path, args.file_timeout, args.test_timeout)

    for result in results():
        passed += _count(result.output, "passed")
        failed += _count(result.output, "failed")
        # 5: the file holds no tests for this platform.
        if result.code in (0, 5):
            print(f"ok    {result.path} ({result.seconds:.0f} s)", flush=True)
            continue
        bad.append(result.path.name)
        if result.timed_out:
            headline = f"{result.path.name}: still running after {args.file_timeout} s, stopped"
        else:
            headline = f"{result.path.name}: exit code {result.code}"
        print(f"FAIL  {result.path} ({result.seconds:.0f} s)")
        print(result.output)
        print(headline)
        print("last test started: " + last_test(result.output), flush=True)
        if on_github:
            _annotate(result, headline)
    summary = (f"{passed} passed, {failed} failed in {len(files)} files; "
               f"files with failures: {', '.join(bad) if bad else 'none'}")
    print(summary)
    if on_github:
        print(f"::notice title=tests::{summary}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
