"""A current VC runtime is loaded before PyQt5's old one (Windows)."""
import ctypes
import subprocess
import sys

import pytest

from labeling_tool.core import vc_runtime


def test_nothing_happens_off_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(vc_runtime, "folders", lambda: pytest.fail("looked for DLLs"))
    vc_runtime.preload()


def test_the_first_loadable_copy_of_each_dll_is_used(monkeypatch, tmp_path):
    bad, good = tmp_path / "bad", tmp_path / "good"
    for folder in (bad, good):
        folder.mkdir()
        for name in vc_runtime.DLLS:
            (folder / name).touch()
    loaded = []

    def load(path):
        if "bad" in path:
            raise OSError("not a DLL")
        loaded.append(path)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    monkeypatch.setattr(vc_runtime, "folders", lambda: [bad, good])
    vc_runtime.preload()
    assert loaded == [str(good / name) for name in vc_runtime.DLLS]


def test_importing_the_app_does_not_bring_in_qt_first():
    code = ("import sys, labeling_tool; "
            "sys.exit(any(m.startswith('PyQt5') for m in sys.modules))")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows DLLs")
def test_onnxruntime_starts_after_qt():
    code = "import labeling_tool; from PyQt5 import QtWidgets; import onnxruntime"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
