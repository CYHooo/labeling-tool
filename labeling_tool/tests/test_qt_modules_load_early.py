"""Every PyQt5 module is loaded before the first window can become garbage.

PyQt5-sip (12.18) puts a module on its list of modules before that module's
sub-class convertors know their base type. Creating the module's types in
between runs Python code (a scoped enum is a Python enum), so the garbage
collector can run there. If it frees a window that has an event filter
written in Python, Qt calls the filter while the window is destroyed, sip
turns the filter's QObject argument into a Python object, walks the
half-initialised module and reads through a null pointer: a segmentation
fault "while garbage-collecting", in whichever test (or user action) first
imports the module. So no PyQt5 module may be imported for the first time
after windows have been made: the test session loads them all in conftest,
the app at startup.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_PRODUCT = sorted(p for p in (_REPO / "labeling_tool").rglob("*.py")
                  if "tests" not in p.relative_to(_REPO).parts)
_TESTS = sorted([*(_REPO / "labeling_tool" / "tests").glob("*.py"),
                 *(_REPO / "tests").glob("*.py")])

# Runs in a process of its own. argv: the module that stands for "startup",
# then the PyQt5 modules to import afterwards.
_SCRIPT = r"""
import enum, gc, importlib, os, sys
os.environ.setdefault("QT_QPA_PLATFORM",
                      "windows" if sys.platform == "win32" else "offscreen")
importlib.import_module(sys.argv[1])            # everything startup loads
late = [name for name in sys.argv[2:] if name not in sys.modules]
print("first imported after startup:", late, flush=True)

from PyQt5.QtCore import QObject
from PyQt5.QtWidgets import QApplication, QLineEdit, QWidget

app = QApplication.instance() or QApplication([])


class Filter(QObject):
    def eventFilter(self, obj, event):
        return False


class Holder:
    pass


def leave_a_dead_window():
    # Garbage only the collector can free, as a closed labeling window is:
    # clearing the holder frees the window while the filter is still alive.
    holder = Holder()
    holder.me = holder
    window = QWidget()
    edit = QLineEdit(window)
    edit.installEventFilter(Filter(window))
    window.show()
    app.processEvents()
    window.close()
    holder.window = window


leave_a_dead_window()

# The collector runs by chance; here it runs at the worst moment, every time:
# when a module being initialised creates a scoped enum.
gc.disable()
create_enum = enum.EnumMeta.__call__


def collect_then_create(cls, *args, **kwargs):
    gc.collect()
    return create_enum(cls, *args, **kwargs)


enum.EnumMeta.__call__ = collect_then_create
for name in sys.argv[2:]:
    importlib.import_module(name)
print("survived", flush=True)
"""


def _pyqt_modules(files) -> list[str]:
    """The PyQt5 extension modules the given sources import."""
    found = set()
    for path in files:
        text = path.read_text(encoding="utf-8")
        found.update(re.findall(r"\bPyQt5\.(Qt\w+)", text))
        for names in re.findall(r"^\s*from PyQt5 import ([\w, ]+)", text, re.M):
            found.update(n.strip() for n in names.split(",") if n.strip().startswith("Qt"))
    return sorted("PyQt5." + name for name in found)


@pytest.mark.parametrize("startup, files", [
    ("labeling_tool.tests.conftest", _PRODUCT + _TESTS),   # a test session
    ("labeling_tool.app", _PRODUCT),                       # the app
], ids=["tests", "app"])
def test_no_pyqt_module_is_first_imported_after_startup(startup, files):
    modules = _pyqt_modules(files)
    assert "PyQt5.QtWidgets" in modules          # the scan found something
    run = subprocess.run([sys.executable, "-c", _SCRIPT, startup, *modules],
                         cwd=_REPO, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0 and "first imported after startup: []" in run.stdout, (
        f"a PyQt5 module is first imported after {startup} "
        f"(exit code {run.returncode}):\n{run.stdout}\n{run.stderr[-2000:]}")
