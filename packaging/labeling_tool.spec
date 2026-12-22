# PyInstaller spec for LM_LabelingTool (onedir, windowed).
# Windows and Linux: one variant only, the production tool plus the few-shot
# annotation tool (torch/SAM). The lite variant was dropped in v1.3.0 -- see
# docs/superpowers/specs/2026-09-28-ui-refresh-and-rebrand-design.md 2.1.
# Build from the repo root:  pyinstaller --noconfirm packaging/labeling_tool.spec
#
# macOS: the same onedir output wrapped into LM_LabelingTool.app, for the
# architecture of the machine that builds it. Apple Silicon is `full`; Intel
# is `production`, without the few-shot tool (no torch 2.5.1 wheel exists for
# it). See docs/superpowers/specs/2026-12-22-macos-support-design.md and
# packaging/ci/macos-build.sh, which drives this spec.
#
# EVERY macOS difference sits behind IS_MAC. The Windows and Linux runtime
# ids hash the bundle's file paths and sizes, so off macOS this spec must
# hand PyInstaller exactly what it did before the .app existed
# (labeling_tool/tests/test_macos_packaging.py pins the calls).
import os
import platform
import re
import sys

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))


def _not_tests_or_scripts(name):
    return ".tests" not in name and ".scripts" not in name


IS_MAC = sys.platform == "darwin"
VARIANT = "full"
MAC_ARCH = None
if IS_MAC:
    # The build machine's own architecture: each runner builds its own
    # package, never a universal2 one. Naming it makes PyInstaller thin the
    # universal2 binaries some wheels ship (onnxruntime, PyQt5_sip) and fail
    # on one built for the other architecture.
    MAC_ARCH = "arm64" if platform.machine() == "arm64" else "x86_64"
    VARIANT = os.environ.get("LT_VARIANT") or ("full" if MAC_ARCH == "arm64" else "production")
    if VARIANT not in ("full", "production"):
        raise SystemExit(f"LT_VARIANT must be full or production, not {VARIANT!r}")
# False only for `production`: the few-shot tool and all it pulls in stay out.
FEWSHOT = VARIANT == "full"

# .icns for the .app (packaging/make_icon.py writes both from one drawing).
ICON = os.path.join(ROOT, "labeling_tool", "resources", "icon.icns" if IS_MAC else "icon.ico")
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
binaries = []
# labeling_tool imports several modules lazily inside functions
hiddenimports = collect_submodules("labeling_tool", filter=_not_tests_or_scripts)
excludes = []

if FEWSHOT:
    hiddenimports += collect_submodules("annotation_tool", filter=_not_tests_or_scripts)
    # never ship a developer's classes.json; weights are downloaded on first use
    datas += collect_data_files("annotation_tool", excludes=["**/classes.json"])
    # sam2 builds models from hydra yaml configs resolved at runtime
    for pkg in ("sam2", "hydra", "omegaconf"):
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
# nccl is multi-GPU collective communication and cupti is the CUDA
# profiler: neither is reachable from single-card inference, and together
# they are 283 MB unpacked. These excludes only drop them on Windows; on
# Linux libtorch_cuda.so links libnccl.so.2, which PyInstaller collects as
# a symlink, so there is no duplicate data. Everything else under nvidia/
# stays -- cudnn and cublas are required, and the rest cannot be verified
# without a GPU, which CI does not have.
excludes = ["sam3", "triton", "timm", "nvidia.nccl", "nvidia.cuda_cupti"]
if not FEWSHOT:
    # labeling_tool imports all of these lazily, inside the functions that
    # open the few-shot tool, and annotation_tool sits on the path (it is in
    # this repository): without the excludes PyInstaller would follow those
    # imports and bundle half a tool. fewshot_available() then finds no torch
    # and the sign-in window says so (--selftest=production checks it).
    excludes += ["annotation_tool", "sam2", "hydra", "omegaconf", "torch", "torchvision"]

# Extra EXE arguments; empty off macOS, so that call is unchanged there.
MAC_EXE = {"target_arch": MAC_ARCH} if IS_MAC else {}

a = Analysis(
    [os.path.join(ROOT, "labeling_tool", "app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    # noarchive=True writes pure-Python modules as .pyc files under
    # _internal/<package>/ instead of packing them into the exe's PYZ. That
    # is what puts torch/PyQt5/numpy bytecode in the RUNTIME layer: with the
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
    **MAC_EXE,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LM_LabelingTool")

if IS_MAC:
    # LT_VERSION is the tag ("v0.2.24") or "dev-<sha>" (macos-build.sh). The
    # plist wants dotted integers, so a dev build reads 0.0.0 there; the app
    # itself takes its version from Contents/Resources/build-info.json.
    _version = os.environ.get("LT_VERSION", "").lstrip("vV")
    PLIST_VERSION = _version if re.fullmatch(r"\d+(\.\d+){0,2}", _version) else "0.0.0"
    # BUNDLE moves data files (the noarchive .pyc, icons, ONNX models) to
    # Contents/Resources and binaries to Contents/Frameworks, and symlinks
    # each into the other tree. sys._MEIPASS is Contents/Frameworks, and
    # app_paths.bundled_path / resource_path resolve through those links.
    # It signs ad hoc; macos-build.sh signs again after adding build-info.json.
    app = BUNDLE(
        coll,
        name="LM_LabelingTool.app",
        icon=ICON,
        bundle_identifier="com.lastmile.labelingtool",
        version=PLIST_VERSION,
        info_plist={
            "CFBundleVersion": PLIST_VERSION,
            "CFBundleGetInfoString": f"LM_LabelingTool {_version or 'dev'}",
            # opencv-python 4.11.0.86's wheels need macOS 13; macos-build.sh
            # installs no wheel built for anything newer.
            "LSMinimumSystemVersion": "13.0",
            "NSHighResolutionCapable": True,
            "NSPrincipalClass": "NSApplication",
            # The app draws its own dark theme over Qt's default light
            # palette, as on Windows and Linux. Without this, macOS dark mode
            # swaps the palette under every widget the stylesheet does not
            # cover and the result depends on a system setting.
            "NSRequiresAquaSystemAppearance": True,
        },
    )
