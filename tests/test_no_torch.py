"""The app runs without torch: SAM goes through onnxruntime on the CPU."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_app_never_imports_torch():
    # Blocking the imports would only prove the app survives without them;
    # this proves nothing even tries.
    code = (
        "import sys\n"
        "class Spy:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('torch', 'sam2', 'annotation_tool'):\n"
        "            print('IMPORTED', name)\n"
        "sys.meta_path.insert(0, Spy())\n"
        "import labeling_tool.app, labeling_tool.ui.main_window\n"
        "from labeling_tool import selftest\n"
        "for name, check in selftest._checks('full'):\n"
        "    if name.startswith('import '): \n"
        "        try: check()\n"
        "        except ImportError: pass\n"
        "from labeling_tool.ui.login_dialog import LoginDialog\n"
        "from PyQt5.QtWidgets import QApplication\n"
        "app = QApplication([]); LoginDialog().close()\n"
        "print('done')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, text=True,
                         capture_output=True,
                         env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"})
    assert out.returncode == 0, out.stderr
    assert out.stdout.split("\n")[0] == "done", out.stdout
