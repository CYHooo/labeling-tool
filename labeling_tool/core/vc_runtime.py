"""Windows: load a current Visual C++ runtime before PyQt5 brings its own.

PyQt5 5.15 ships a msvcp140.dll from 2019. Whichever copy a process loads
first serves every library in it, and onnxruntime 1.29+ fails to start on
that old one ("DLL initialization routine failed", or an access violation).
This is for source runs, with the msvc-runtime package's copy or the
system's. The packaged app has no old copy (packaging/labeling_tool.spec).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

DLLS = ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll")


def folders() -> list[Path]:
    return [Path(sys.prefix), Path(sys.prefix) / "Scripts",
            Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"]


def preload() -> None:
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return
    import ctypes
    for name in DLLS:
        for folder in folders():
            if (folder / name).is_file():
                try:
                    ctypes.WinDLL(str(folder / name))
                    break
                except OSError:
                    continue        # the next copy, else whatever Qt brings
