"""packaging/ci/test_each_file.py: the suite as test.yml runs it, every test
file in a process of its own.

On Windows the suite has only ever passed that way (one process for all of
it crashed in Qt part-way through, taking the remaining files' results with
it), and a run of one process per file is also what shows which FILE hung:
the runner's own limit ends a file whose process stopped answering, and
pytest's faulthandler limit ends a single hung test, both by name.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNNER = REPO / "packaging" / "ci" / "test_each_file.py"

sys.path.insert(0, str(RUNNER.parent))
import test_each_file as runner  # noqa: E402


def _run(tmp_path, files, *args, **env):
    folder = tmp_path / "suite"
    folder.mkdir()
    for name, body in files.items():
        (folder / name).write_text(body, encoding="utf-8")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "GITHUB_"))}
    return subprocess.run([sys.executable, str(RUNNER), *args, str(folder)], capture_output=True,
                          text=True, timeout=80, cwd=tmp_path, env={**clean, **env})


def test_every_file_runs_alone_and_only_failures_are_shown(tmp_path):
    result = _run(tmp_path, {
        "test_good.py": "def test_one():\n    pass\n\ndef test_two():\n    print('quiet')\n",
        "test_bad.py": "def test_breaks():\n    assert 1 == 2, 'the reason'\n",
        "helper.py": "raise SystemExit('not a test file')\n",
    })
    assert result.returncode == 1, result.stdout + result.stderr
    assert "test_bad.py::test_breaks FAILED" in result.stdout and "the reason" in result.stdout
    assert "test_good.py::test_one" not in result.stdout
    assert "2 passed, 1 failed in 2 files; files with failures: test_bad.py" in result.stdout


def test_a_green_suite_exits_zero(tmp_path):
    result = _run(tmp_path, {"test_a.py": "def test_a():\n    pass\n",
                             "test_b.py": "import pytest\n\n@pytest.mark.skip\ndef test_b():\n    pass\n"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed, 0 failed in 2 files; files with failures: none" in result.stdout


def test_a_crash_ends_one_file_and_the_others_still_report(tmp_path):
    result = _run(tmp_path, {
        "test_crash.py": "import os\n\ndef test_before():\n    pass\n\ndef test_dies():\n    os._exit(3)\n",
        "test_fine.py": "def test_fine():\n    pass\n"})
    assert result.returncode == 1
    assert "files with failures: test_crash.py" in result.stdout
    # the test that was running when the process went away
    assert "last test started: " in result.stdout and "test_crash.py::test_dies" in result.stdout


def test_a_hung_test_is_ended_quickly_and_named(tmp_path):
    """pytest's own limit: the test's name and where it hung, then exit."""
    started = time.monotonic()
    result = _run(tmp_path, {"test_hang.py": "import time\n\ndef test_waits_forever():\n    time.sleep(600)\n"},
                  "--test-timeout", "2")
    assert time.monotonic() - started < 40
    assert result.returncode == 1
    assert "test_hang.py::test_waits_forever" in result.stdout
    assert "time.sleep(600)" in result.stdout or "Timeout" in result.stdout


def test_a_file_that_stops_answering_is_killed_with_its_children_and_named(tmp_path):
    """The runner's own limit, for what pytest's cannot end: here a hang
    while the file is still being imported, with a child process alive."""
    marker = tmp_path / "child.pid"
    body = ("import subprocess, sys, time\n"
            f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
            f"open({str(marker)!r}, 'w').write(str(child.pid))\n"
            "time.sleep(600)\n")
    started = time.monotonic()
    result = _run(tmp_path, {"test_stuck.py": body}, "--file-timeout", "3")
    assert time.monotonic() - started < 40
    assert result.returncode == 1
    assert "test_stuck.py: still running after 3 s, stopped" in result.stdout
    child = int(marker.read_text())
    for _ in range(50):
        if not runner.is_alive(child):
            break
        time.sleep(0.1)
    assert not runner.is_alive(child)


def test_failures_become_annotations_on_github(tmp_path):
    result = _run(tmp_path, {"test_bad.py": "def test_breaks():\n    assert 1 == 2\n"},
                  GITHUB_ACTIONS="true")
    assert "::error title=test_bad.py::" in result.stdout
    annotation = next(l for l in result.stdout.splitlines() if l.startswith("::error title=test_bad.py::"))
    assert "%0A" in annotation and "test_breaks" in annotation


def test_the_default_is_the_repositorys_test_folders_and_a_bounded_run():
    assert runner.DEFAULT_FOLDERS == ("tests", "labeling_tool/tests")
    command = runner.pytest_command(Path("tests/test_x.py"), 120)
    assert command[:5] == [sys.executable, "-X", "faulthandler", "-m", "pytest"]
    assert "-v" in command                      # names each test as it starts
    joined = " ".join(command)
    assert "-o faulthandler_timeout=120" in joined and "-o faulthandler_exit_on_timeout=true" in joined
    assert 0 < runner.DEFAULT_TEST_TIMEOUT < runner.DEFAULT_FILE_TIMEOUT <= 900


def test_no_test_files_is_an_error_not_a_green_run(tmp_path):
    result = _run(tmp_path, {"readme.txt": "nothing"})
    assert result.returncode != 0 and "no test files" in result.stderr


def test_files_that_press_keys_run_one_at_a_time_after_the_others(tmp_path):
    """Two of them at once take the keyboard from each other on Windows.
    Each file here writes when it starts and ends; "QTest.key" marks it."""
    body = ("import time\n# {mark}\n\ndef test_it():\n"
            "    with open('order.txt', 'a') as fh:\n        fh.write('{name} starts\\n')\n"
            "    time.sleep(0.3)\n"
            "    with open('order.txt', 'a') as fh:\n        fh.write('{name} ends\\n')\n")
    files = {f"test_{n}.py": body.format(name=n, mark="QTest.keyClick" if n[0] == "k" else "")
             for n in ("a", "k1", "k2", "z")}
    result = _run(tmp_path, files, "--keyboard-alone")
    assert result.returncode == 0 and "4 passed" in result.stdout, result.stdout
    order = (tmp_path / "order.txt").read_text().splitlines()
    assert order[-4:] == ["k1 starts", "k1 ends", "k2 starts", "k2 ends"]
