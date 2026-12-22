# PyInstaller spec for LM_LabelingTool (onedir, windowed).
# SAM runs through onnxruntime on the CPU: no GPU stack is bundled.
# Build from the repo root:  pyinstaller --noconfirm packaging/labeling_tool.spec
import os

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))


def _not_tests_or_scripts(name):
    return ".tests" not in name and ".scripts" not in name


ICON = os.path.join(ROOT, "labeling_tool", "resources", "icon.ico")
# One PNG per size app.py's QIcon.addFile() loop loads (16/32/48/256) -- see
# packaging/make_icon.py's PNG_SIZES. A single 256px file would make Qt
# rescale it generically for the taskbar/title bar, losing the hand-tuned
# small-size renders make_icon.py produces.
ICON_PNGS = [os.path.join(ROOT, "labeling_tool", "resources", f"icon-{px}.png")
             for px in (16, 32, 48, 256)]
# The ONNX models go BESIDE labeling_tool/, not inside it: they ship in the
# runtime layer, and the app-layer installer clears _internal\labeling_tool
# wholesale to drop stale bytecode. Inside, they would be deleted by a
# package that does not carry them (CI run 36670089766).
datas = [(os.path.join(ROOT, "labeling_tool", "models", "sam", "*.onnx"),
          os.path.join("models", "sam"))]
# needed at runtime as well as in the exe's resources: the title bar
# and taskbar icon come from QApplication.setWindowIcon, not from
# the PE resource below. PNGs are used on both platforms; the .ico
# remains only for the Windows executable's own resource.
datas += [(png, os.path.join("labeling_tool", "resources")) for png in ICON_PNGS]
# Button/label icons (labeling_tool/ui/icons.py) and their license. App layer:
# _internal/labeling_tool/ ships in the update zip.
datas += [(os.path.join(ROOT, "labeling_tool", "resources", "icons", "*.svg"),
           os.path.join("labeling_tool", "resources", "icons")),
          (os.path.join(ROOT, "labeling_tool", "resources", "icons", "LICENSE-lucide.txt"),
           os.path.join("labeling_tool", "resources", "icons"))]
# labeling_tool imports several modules lazily inside functions
hiddenimports = collect_submodules("labeling_tool", filter=_not_tests_or_scripts)
# Crack tracing. skimage loads its submodules lazily, so name them.
hiddenimports += ["skimage.filters", "skimage.graph"]

a = Analysis(
    [os.path.join(ROOT, "labeling_tool", "app.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=hiddenimports,
    # noarchive=True writes pure-Python modules as .pyc files under
    # _internal/<package>/ instead of packing them into the exe's PYZ. That
    # is what puts PyQt5/numpy bytecode in the RUNTIME layer: with the
    # PYZ, all of it rode inside the exe and every code change shipped ~38 MB
    # of unchanged third-party bytecode.
    noarchive=True,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LM_LabelingTool",
    console=False,
    upx=False,
    icon=ICON,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LM_LabelingTool")
