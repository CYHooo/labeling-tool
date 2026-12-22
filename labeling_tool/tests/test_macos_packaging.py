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
