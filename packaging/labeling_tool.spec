# PyInstaller spec for LM_LabelingTool (onedir, windowed).
# SAM runs through onnxruntime: on the CPU, or on any graphics card through
# its small WebGPU plugin. No CUDA is bundled.
# Build from the repo root:  pyinstaller --noconfirm packaging/labeling_tool.spec
#
# macOS: the same onedir output wrapped into LM_LabelingTool.app, for the
# architecture of the machine that builds it. See docs/superpowers/specs/2026-12-22-macos-support-design.md and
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

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))


def _not_tests_or_scripts(name):
    return ".tests" not in name and ".scripts" not in name


IS_MAC = sys.platform == "darwin"
MAC_ARCH = None
if IS_MAC:
    # The build machine's own architecture: each runner builds its own
    # package, never a universal2 one. Naming it makes PyInstaller thin the
    # universal2 binaries some wheels ship (onnxruntime, PyQt5_sip) and fail
    # on one built for the other architecture.
    MAC_ARCH = "arm64" if platform.machine() == "arm64" else "x86_64"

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
          os.path.join("models", "sam")),
         (os.path.join(ROOT, "labeling_tool", "models", "sam", "*.npz"),
          os.path.join("models", "sam"))]
# needed at runtime as well as in the exe's resources: the title bar
# and taskbar icon come from QApplication.setWindowIcon, not from
# the PE resource below. PNGs are used on both platforms; the .ico
# remains only for the Windows executable's own resource.
datas += [(png, os.path.join("labeling_tool", "resources")) for png in ICON_PNGS]
# Button/label icons (labeling_tool/ui/icons.py) and their licenses (Lucide,
# Phosphor: one LICENSE-<source>.txt each). App layer:
# _internal/labeling_tool/ ships in the update zip.
datas += [(os.path.join(ROOT, "labeling_tool", "resources", "icons", "*.svg"),
           os.path.join("labeling_tool", "resources", "icons")),
          (os.path.join(ROOT, "labeling_tool", "resources", "icons", "LICENSE-*.txt"),
           os.path.join("labeling_tool", "resources", "icons")),
          (os.path.join(ROOT, "labeling_tool", "resources", "qt", "*.qm"),
           os.path.join("labeling_tool", "resources", "qt"))]
# labeling_tool imports several modules lazily inside functions
hiddenimports = collect_submodules("labeling_tool", filter=_not_tests_or_scripts)

# The plugin is loaded by path (core/sam/gpu.py), so nothing links to it.
binaries = collect_dynamic_libs("onnxruntime_ep_webgpu")
if sys.platform == "win32":
    # A current VC runtime at the bundle's root, and below in the place of
    # PyQt5's own copies from 2019: whichever loads first serves the whole
    # process, and onnxruntime crashes on the old one.
    vc_runtime = {}
    for _name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll",
                  "msvcp140_1.dll"):
        _found = [p for p in (os.path.join(sys.prefix, _name),
                              os.path.join(sys.prefix, "Scripts", _name))
                  if os.path.isfile(p)]
        if not _found:
            raise SystemExit(f"{_name} not found: install msvc-runtime")
        binaries.append((_found[0], "."))
        vc_runtime[_name] = _found[0]

# Extra EXE arguments; empty off macOS, so that call is unchanged there.
MAC_EXE = {"target_arch": MAC_ARCH} if IS_MAC else {}

a = Analysis(
    [os.path.join(ROOT, "labeling_tool", "app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    # noarchive=True writes pure-Python modules as .pyc files under
    # _internal/<package>/ instead of packing them into the exe's PYZ. That
    # is what puts PyQt5/numpy bytecode in the RUNTIME layer: with the
    # PYZ, all of it rode inside the exe and every code change shipped ~38 MB
    # of unchanged third-party bytecode.
    noarchive=True,
)
if sys.platform == "win32":
    a.binaries = [(dest, vc_runtime.get(dest.replace("\\", "/").rpartition("/")[2].lower(), src), kind)
                  for dest, src, kind in a.binaries]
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
            "LSMinimumSystemVersion": "14.0",
            "NSHighResolutionCapable": True,
            "NSPrincipalClass": "NSApplication",
            # The app draws its own dark theme over Qt's default light
            # palette, as on Windows and Linux. Without this, macOS dark mode
            # swaps the palette under every widget the stylesheet does not
            # cover and the result depends on a system setting.
            "NSRequiresAquaSystemAppearance": True,
        },
    )
