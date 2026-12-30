"""Writable locations: unchanged from source, platform-specific when frozen.

Frozen Windows keeps the pre-existing rule (beside the exe) byte for byte.
Frozen Linux writes under the XDG data dir instead, since the deb installs to
/opt, which is root-owned and read-only."""
import os
import subprocess
import sys
from pathlib import Path

from labeling_tool.core import app_paths

ROOT = Path(__file__).resolve().parent.parent


def test_source_mode_paths_are_unchanged():
    from labeling_tool.ui.dialog_helpers import CONFIG_PATH
    from labeling_tool.session.workspace import DEFAULT_DATA_ROOT
    assert not app_paths.is_frozen()
    assert app_paths.app_home() == ROOT
    assert CONFIG_PATH == ROOT / "labeling_tool" / "config.json"
    assert DEFAULT_DATA_ROOT == ROOT / "labeling_tool" / "data"


def test_frozen_helpers(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "LabelingTool.exe"))
    assert app_paths.is_frozen()

    # Windows: the install is per-user and portable, so writable state sits
    # beside the executable. This must hold byte for byte, on any host this
    # test runs on, not just on a Windows machine.
    monkeypatch.setattr(sys, "platform", "win32")
    assert app_paths.app_home() == tmp_path
    assert app_paths.writable_path(Path("ignored"), "config.json") == tmp_path / "config.json"

    # Linux: /opt is root-owned and read-only, so writable state moves under
    # the XDG data dir instead.
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert app_paths.writable_path(Path("ignored"), "config.json") == \
        tmp_path / "xdg" / "lm-labeling-tool" / "config.json"


def _frozen_module_constants(exe, platform, env=None):
    """Module-level constants are computed at import, so check them in a
    fresh interpreter that pretends to be the PyInstaller build for the
    given platform."""
    code = (
        # Faking sys.platform makes any stdlib module first imported afterwards
        # take its Windows branch (python3.12's shutil does `import _winapi`),
        # which cannot exist here. So load the stdlib first, fake the
        # platform last.
        "import sys, shutil, tempfile, pathlib, json, subprocess\n"
        "sys.frozen = True; sys.executable = %r; sys.platform = %r\n"
        "from labeling_tool.ui import dialog_helpers as d\n"
        "from labeling_tool.session import workspace as w\n"
        "print(d.CONFIG_PATH, w.DEFAULT_DATA_ROOT, sep='\\n')\n"
    ) % (str(exe), platform)
    run_env = {**os.environ, **(env or {})}
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=run_env,
                            capture_output=True, text=True)
    # Surface the child's traceback: a bare CalledProcessError hides it.
    assert result.returncode == 0, result.stderr
    return [Path(p) for p in result.stdout.split("\n")[:2]]


def test_frozen_module_constants_live_next_to_exe_on_windows(tmp_path):
    exe = tmp_path / "LabelingTool.exe"
    assert _frozen_module_constants(exe, "win32") == [
        tmp_path / "config.json",
        tmp_path / "data",
    ]


def test_frozen_module_constants_use_xdg_data_home_on_linux(tmp_path):
    exe = tmp_path / "opt" / "lm-labeling-tool" / "LM_LabelingTool"
    xdg = tmp_path / "xdg"
    base = xdg / "lm-labeling-tool"
    assert _frozen_module_constants(exe, "linux", {"XDG_DATA_HOME": str(xdg)}) == [
        base / "config.json",
        base / "data",
    ]


def test_upload_cli_reuses_config_path():
    from tools import upload_session_cli
    from labeling_tool.ui import dialog_helpers
    # it reads config.json through the app's own reader, so from the same path
    assert upload_session_cli.load_config is dialog_helpers.load_config


def test_importing_app_paths_does_not_pull_in_main_window():
    # labeling_tool.core.__init__ must lazily export MainWindow so that importing
    # app_paths does not drag in PyQt5/cv2/the whole main window.
    code = (
        "import sys\n"
        "import labeling_tool.core.app_paths\n"
        "assert 'labeling_tool.core.window' not in sys.modules\n"
        "assert 'PyQt5' not in sys.modules\n"
        "print('ok')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout.strip()
    assert out == "ok"


def test_core_main_window_still_importable():
    from labeling_tool.core import MainWindow
    from labeling_tool.core.window.main_window import MainWindow as CoreMainWindow
    assert MainWindow is CoreMainWindow
