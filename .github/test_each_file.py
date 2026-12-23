"""Run every test file in a process of its own, four at a time: a crash ends
one file only. Failures become workflow annotations. Temporary, like
gpu-probe.yml."""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def run(path):
    done = subprocess.run(
        [sys.executable, "-X", "faulthandler", "-m", "pytest", str(path), "-v", "-p",
         "no:cacheprovider", "--tb=short"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace")
    return path, done.returncode, done.stdout


files = sorted([*Path("tests").glob("test_*.py"), *Path("labeling_tool/tests").glob("test_*.py")])
only = os.environ.get("ONLY", "").split()
if only:
    files = [f for f in files if f.stem in only]
passed, bad = 0, []
with ThreadPoolExecutor(4) as pool:
    for path, code, out in pool.map(run, files):
        found = re.search(r"(\d+) passed", out)
        passed += int(found.group(1)) if found else 0
        if code not in (0, 5):
            bad.append(path.name)
            print(out)
            lines = [line[:230] for line in out.splitlines()
                     if re.match(r"FAILED|ERROR|E  |Windows fatal|  File .*labeling.tool", line)
                     or line.rstrip().endswith("::")]
            running = [line for line in out.splitlines() if "::test_" in line][-1:]
            text = "%0A".join([f"exit {code}", *lines[:28], "last: " + "".join(running)[:200]])
            print(f"::notice title={path.name}::{text}")
print(f"::notice title=tests::{passed} passed; files with failures: {bad or 'none'}")
sys.exit(bool(bad))
