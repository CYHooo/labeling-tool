"""The macOS packages: one .app in one dmg per architecture, built by
packaging/ci/macos-build.sh from packaging/labeling_tool.spec in
.github/workflows/macos.yml.

Nothing here needs a Mac. What only a macOS runner can show (the bundle
starts, codesign accepts it, the dmg mounts) is checked by the build script
itself; these tests hold the parts that can be wrong before a run starts.
Design: docs/superpowers/specs/2026-12-22-macos-support-design.md.
"""
import importlib.util
import struct
from pathlib import Path

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
RESOURCES = REPO / "labeling_tool" / "resources"
ICNS = RESOURCES / "icon.icns"


def _load_make_icon():
    spec = importlib.util.spec_from_file_location(
        "make_icon", REPO / "packaging" / "make_icon.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---- icon.icns ---------------------------------------------------------------

def _icns_entries(data: bytes) -> dict[bytes, bytes]:
    """{type: payload} of an ICNS file, read without Pillow so the test does
    not check the writer with its own reader."""
    assert data[:4] == b"icns"
    assert struct.unpack(">I", data[4:8])[0] == len(data)
    entries, pos = {}, 8
    while pos < len(data):
        kind, size = data[pos:pos + 4], struct.unpack(">I", data[pos + 4:pos + 8])[0]
        entries[kind] = data[pos + 8:pos + size]
        pos += size
    return entries


def test_the_icns_is_committed_with_every_size_macos_asks_for():
    entries = _icns_entries(ICNS.read_bytes())
    # ic07-ic10: 128, 256, 512, 1024; ic11-ic14: the @2x of 16, 32, 128, 256.
    expected = {b"ic07": 128, b"ic08": 256, b"ic09": 512, b"ic10": 1024,
                b"ic11": 32, b"ic12": 64, b"ic13": 256, b"ic14": 512}
    for kind, px in expected.items():
        payload = entries[kind]
        assert payload[:8] == b"\x89PNG\r\n\x1a\n", kind
        width, height = struct.unpack(">II", payload[16:24])
        assert (width, height) == (px, px), kind


def test_the_icns_keeps_apples_margin_around_the_mark():
    """macOS draws the icon edge to edge in its slot: without the template's
    transparent margin it looks a size larger than its neighbours."""
    img = Image.open(ICNS)
    img.load()
    img = img.convert("RGBA")
    assert img.size == (1024, 1024)
    left, top, right, bottom = img.getchannel("A").getbbox()
    assert 90 <= left <= 110 and 90 <= top <= 110
    assert 914 <= right <= 934 and 914 <= bottom <= 934
    assert img.getpixel((512, 512))[3] == 255
    assert img.getpixel((2, 2))[3] == 0


def test_make_icon_writes_the_icns_beside_the_other_icons():
    make_icon = _load_make_icon()
    assert make_icon.ICNS_SIZES == (32, 64, 128, 256, 512, 1024)
    source = (REPO / "packaging" / "make_icon.py").read_text(encoding="utf-8")
    assert 'resources / "icon.icns"' in source


def test_make_icon_reproduces_the_committed_icns(tmp_path):
    """The committed file is this script's output, not a hand-made one. The
    font it draws with is a Linux path and its revision moves antialiased
    edges, so this compares structure and pixels with a tolerance."""
    make_icon = _load_make_icon()
    if not Path(make_icon.FONT).is_file():
        pytest.skip(f"{make_icon.FONT} not installed")
    from PIL import ImageChops
    out = tmp_path / "icon.icns"
    make_icon.write_icns(out)
    fresh, shipped = _icns_entries(out.read_bytes()), _icns_entries(ICNS.read_bytes())
    assert list(fresh) == list(shipped)
    a, b = Image.open(out), Image.open(ICNS)
    a.load(), b.load()
    diff = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
    assert max(high for _, high in (band.getextrema() for band in diff.split())) <= 64


# ---- labeling_tool.spec ------------------------------------------------------
SPEC = REPO / "packaging" / "labeling_tool.spec"
FEWSHOT_PACKAGES = ("annotation_tool", "sam2", "hydra", "omegaconf")


def _run_spec(monkeypatch, platform_name, machine="x86_64", env=None, text=None):
    """Execute the spec with recording stand-ins for PyInstaller's build
    classes and collectors, as if on `platform_name`. Returns {class name:
    (args, kwargs)}; a class the spec never calls is absent."""
    hooks = pytest.importorskip("PyInstaller.utils.hooks")
    import platform
    import sys
    from types import SimpleNamespace

    monkeypatch.setattr(hooks, "collect_submodules",
                        lambda pkg, filter=None: [f"{pkg}.sub"])
    monkeypatch.setattr(hooks, "collect_data_files",
                        lambda pkg, excludes=None: [(f"{pkg}/data.bin", pkg)])
    monkeypatch.setattr(hooks, "collect_all",
                        lambda pkg: ([(f"{pkg}/all.yaml", pkg)], [(f"{pkg}/lib.so", pkg)], [f"{pkg}.hidden"]))
    monkeypatch.setattr(sys, "platform", platform_name)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    for name in ("LT_VARIANT", "LT_VERSION"):
        monkeypatch.delenv(name, raising=False)
    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)

    calls = {}

    def recorder(kind):
        def build(*args, **kwargs):
            assert kind not in calls, f"{kind} called twice"
            calls[kind] = (args, kwargs)
            return SimpleNamespace(kind=kind, pure=f"{kind}.pure", scripts=f"{kind}.scripts",
                                   binaries=f"{kind}.binaries", datas=f"{kind}.datas")
        return build

    scope = {kind: recorder(kind) for kind in ("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE")}
    scope["SPECPATH"] = str(REPO / "packaging")
    exec(compile(text or SPEC.read_text(encoding="utf-8"), str(SPEC), "exec"), scope)
    return calls


def _collected_packages(analysis_kwargs) -> set[str]:
    names = {h.split(".")[0] for h in analysis_kwargs["hiddenimports"]}
    names |= {Path(src).parts[0] for src, _ in analysis_kwargs["datas"] if not Path(src).is_absolute()}
    names |= {Path(src).parts[0] for src, _ in analysis_kwargs["binaries"]}
    return names


@pytest.mark.parametrize("platform_name", ["linux", "win32"])
def test_off_macos_the_spec_hands_pyinstaller_what_it_always_did(monkeypatch, platform_name):
    """The Windows and Linux runtime ids hash the bundle's paths and sizes:
    a changed argument here is a 1.5 GB update for every user. The macOS
    environment variables are set to show they are not even read."""
    calls = _run_spec(monkeypatch, platform_name, machine="arm64",
                      env={"LT_VARIANT": "production", "LT_VERSION": "v9.9.9"})
    assert set(calls) == {"Analysis", "PYZ", "EXE", "COLLECT"}, "BUNDLE is macOS only"

    args, kwargs = calls["Analysis"]
    assert args == ([str(REPO / "labeling_tool" / "app.py")],)
    assert set(kwargs) == {"pathex", "binaries", "datas", "hiddenimports", "excludes", "noarchive"}
    assert kwargs["pathex"] == [str(REPO)] and kwargs["noarchive"] is True
    assert kwargs["excludes"] == ["sam3", "triton", "timm", "nvidia.nccl", "nvidia.cuda_cupti"]
    assert kwargs["hiddenimports"] == ["labeling_tool.sub", "annotation_tool.sub",
                                       "sam2.hidden", "hydra.hidden", "omegaconf.hidden"]
    assert kwargs["binaries"] == [("sam2/lib.so", "sam2"), ("hydra/lib.so", "hydra"),
                                  ("omegaconf/lib.so", "omegaconf")]
    resources = REPO / "labeling_tool" / "resources"
    assert kwargs["datas"] == (
        [(str(REPO / "labeling_tool" / "models" / "sam" / "*.onnx"), str(Path("models") / "sam"))]
        + [(str(resources / f"icon-{px}.png"), str(Path("labeling_tool") / "resources"))
           for px in (16, 32, 48, 256)]
        + [(str(resources / "icons" / "*.svg"), str(Path("labeling_tool") / "resources" / "icons")),
           (str(resources / "icons" / "LICENSE-lucide.txt"),
            str(Path("labeling_tool") / "resources" / "icons"))]
        + [("annotation_tool/data.bin", "annotation_tool")]
        + [(f"{pkg}/all.yaml", pkg) for pkg in ("sam2", "hydra", "omegaconf")])

    assert calls["PYZ"] == (("Analysis.pure",), {})
    args, kwargs = calls["EXE"]
    assert args[1:] == ("Analysis.scripts", [])
    assert kwargs == {"exclude_binaries": True, "name": "LM_LabelingTool", "console": False,
                      "upx": False, "icon": str(resources / "icon.ico")}
    args, kwargs = calls["COLLECT"]
    assert args[1:] == ("Analysis.binaries", "Analysis.datas")
    assert kwargs == {"strip": False, "upx": False, "name": "LM_LabelingTool"}


def test_on_apple_silicon_the_spec_builds_the_full_app_bundle(monkeypatch):
    calls = _run_spec(monkeypatch, "darwin", machine="arm64", env={"LT_VERSION": "v0.2.24"})
    analysis = calls["Analysis"][1]
    assert set(FEWSHOT_PACKAGES) <= _collected_packages(analysis)
    assert "torch" not in analysis["excludes"] and "annotation_tool" not in analysis["excludes"]
    exe = calls["EXE"][1]
    assert exe["target_arch"] == "arm64"
    assert exe["icon"] == str(ICNS) and exe["console"] is False

    args, bundle = calls["BUNDLE"]
    assert [a.kind for a in args] == ["COLLECT"]
    assert bundle["name"] == "LM_LabelingTool.app"
    assert bundle["icon"] == str(ICNS)
    assert bundle["bundle_identifier"] == "com.lastmile.labelingtool"
    assert bundle["version"] == "0.2.24"
    plist = bundle["info_plist"]
    assert plist["CFBundleVersion"] == "0.2.24"
    assert plist["LSMinimumSystemVersion"] == "13.0"
    assert plist["NSHighResolutionCapable"] is True
    # dark-mode-safe: one appearance whatever the system setting
    assert plist["NSRequiresAquaSystemAppearance"] is True


def test_on_intel_the_spec_builds_production_without_the_fewshot_stack(monkeypatch):
    calls = _run_spec(monkeypatch, "darwin", machine="x86_64")
    analysis = calls["Analysis"][1]
    assert not set(FEWSHOT_PACKAGES) & _collected_packages(analysis)
    assert "labeling_tool" in _collected_packages(analysis)
    for name in (*FEWSHOT_PACKAGES, "torch", "torchvision"):
        assert name in analysis["excludes"], name
    assert calls["EXE"][1]["target_arch"] == "x86_64"
    assert calls["BUNDLE"][1]["name"] == "LM_LabelingTool.app"


def test_the_variant_can_be_named_but_only_a_known_one(monkeypatch):
    calls = _run_spec(monkeypatch, "darwin", machine="arm64", env={"LT_VARIANT": "production"})
    assert "torch" in calls["Analysis"][1]["excludes"]
    with pytest.raises(SystemExit):
        _run_spec(monkeypatch, "darwin", machine="arm64", env={"LT_VARIANT": "lite"})


@pytest.mark.parametrize("lt_version, plist_version", [
    ("v0.2.24", "0.2.24"), ("1.3", "1.3"), ("dev-abc1234", "0.0.0"), (None, "0.0.0"),
])
def test_the_plist_version_is_dotted_integers_or_zero(monkeypatch, lt_version, plist_version):
    """A dev build's "dev-<sha>" is not a version Launch Services accepts;
    the app reads its real version from build-info.json either way."""
    env = {"LT_VERSION": lt_version} if lt_version else {}
    bundle = _run_spec(monkeypatch, "darwin", machine="arm64", env=env)["BUNDLE"][1]
    assert bundle["version"] == plist_version
    assert bundle["info_plist"]["CFBundleVersion"] == plist_version


def test_the_bundle_identifier_matches_nothing_else_in_the_repo_by_accident():
    """One identifier, defined once: macOS keys preferences, the quarantine
    record and the updater's own checks on it."""
    assert SPEC.read_text(encoding="utf-8").count("com.lastmile.labelingtool") == 1
