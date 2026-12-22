"""packaging/macho_audit.py: every binary in the .app runs on the package's
architecture and on the macOS version Info.plist promises.

The Mach-O files here are built by hand, so the checks run on any OS."""
import os
import struct
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
# The packaging/ directory itself, module by bare name: see
# test_lock_parity.py for why it never goes through the name "packaging".
sys.path.insert(0, str(REPO / "packaging"))
import macho_audit  # noqa: E402

X86_64, ARM64 = 0x01000007, 0x0100000C


def _version(major, minor, patch=0):
    return (major << 16) | (minor << 8) | patch


def _thin(cputype, commands):
    body = b"".join(struct.pack("<2I", cmd, 8 + len(payload)) + payload
                    for cmd, payload in commands)
    header = struct.pack("<8I", macho_audit.MH_MAGIC_64, cputype, 0, 6,
                         len(commands), len(body), 0, 0)
    return header + body


def _build_version(major, minor, platform=macho_audit.PLATFORM_MACOS):
    return (macho_audit.LC_BUILD_VERSION,
            struct.pack("<4I", platform, _version(major, minor), _version(15, 0), 0))


def _version_min(major, minor):
    return (macho_audit.LC_VERSION_MIN_MACOSX,
            struct.pack("<2I", _version(major, minor), _version(10, 15)))


_OTHER = (0x19, b"\0" * 64)   # an LC_SEGMENT_64-sized command to step over


def _fat(*thins):
    header = struct.pack(">2I", macho_audit.FAT_MAGIC, len(thins))
    offset, entries, blobs = 4096, b"", b""
    for blob in thins:
        cputype = struct.unpack_from("<I", blob, 4)[0]
        entries += struct.pack(">5I", cputype, 0, offset, len(blob), 12)
        blobs += blob.ljust(4096, b"\0")
        offset += 4096
    return (header + entries).ljust(4096, b"\0") + blobs


def test_a_thin_binary_reports_its_architecture_and_minimum_macos():
    data = _thin(ARM64, [_OTHER, _build_version(11, 0), _OTHER])
    assert macho_audit.parse_macho(data) == [macho_audit.Slice("arm64", (11, 0, 0))]


def test_the_older_load_command_is_read_too():
    """Binaries linked before Xcode 10 (numpy's x86_64 wheel) record
    LC_VERSION_MIN_MACOSX instead of LC_BUILD_VERSION."""
    data = _thin(X86_64, [_version_min(10, 9)])
    assert macho_audit.parse_macho(data) == [macho_audit.Slice("x86_64", (10, 9, 0))]


def test_a_universal_binary_reports_every_slice():
    data = _fat(_thin(X86_64, [_version_min(10, 13)]), _thin(ARM64, [_build_version(11, 0)]))
    assert macho_audit.parse_macho(data) == [
        macho_audit.Slice("x86_64", (10, 13, 0)), macho_audit.Slice("arm64", (11, 0, 0))]


def test_a_build_version_for_another_platform_is_not_a_macos_minimum():
    data = _thin(ARM64, [_build_version(17, 0, platform=2)])   # 2 = iOS
    assert macho_audit.parse_macho(data) == [macho_audit.Slice("arm64", None)]


def test_what_is_not_mach_o_is_ignored():
    for data in (b"", b"abc", b"\x89PNG\r\n\x1a\n" + b"\0" * 64, b"#!/bin/sh\necho\n" * 8,
                 # a Java class file shares the fat magic number
                 struct.pack(">2I", macho_audit.FAT_MAGIC, 52) + b"\0" * 64,
                 # a truncated header
                 struct.pack("<I", macho_audit.MH_MAGIC_64) + b"\0" * 8):
        assert macho_audit.parse_macho(data) == []


def _bundle(tmp_path, files):
    app = tmp_path / "X.app"
    for rel, data in files.items():
        path = app / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return app


def test_a_bundle_within_its_promise_passes(tmp_path, capsys):
    app = _bundle(tmp_path, {
        "Contents/MacOS/X": _thin(ARM64, [_build_version(11, 0)]),
        "Contents/Frameworks/cv2/cv2.abi3.so": _thin(ARM64, [_build_version(13, 0)]),
        "Contents/Frameworks/onnx.so": _fat(_thin(X86_64, [_version_min(10, 15)]),
                                            _thin(ARM64, [_build_version(11, 0)])),
        "Contents/Resources/icon.icns": b"icns" + b"\0" * 64,
    })
    assert macho_audit.audit(app, (13, 0, 0), "arm64") == (3, [])
    assert macho_audit.main([str(app), "--max-macos", "13.0", "--arch", "arm64"]) == 0
    assert "3 binaries checked" in capsys.readouterr().out


def test_a_library_built_for_a_newer_macos_is_named(tmp_path, capsys):
    """scipy 1.17.1's macosx_14_0 wheel: imports fine on the macOS 15 build
    machine and fails on the macOS 13 the package claims to support."""
    app = _bundle(tmp_path, {
        "Contents/MacOS/X": _thin(ARM64, [_build_version(11, 0)]),
        "Contents/Frameworks/scipy/_flapack.so": _thin(ARM64, [_build_version(14, 0)]),
    })
    count, problems = macho_audit.audit(app, (13, 0, 0), "arm64")
    assert count == 2
    assert problems == ["Contents/Frameworks/scipy/_flapack.so: needs macOS 14.0.0"]
    assert macho_audit.main([str(app), "--max-macos", "13.0", "--arch", "arm64"]) == 1
    assert "scipy/_flapack.so: needs macOS 14.0.0" in capsys.readouterr().out


def test_only_the_packages_own_architecture_has_to_fit(tmp_path):
    """A universal library left unthinned: the x86_64 half may need
    anything, an arm64 package never loads it."""
    app = _bundle(tmp_path, {"lib.dylib": _fat(_thin(X86_64, [_build_version(14, 0)]),
                                               _thin(ARM64, [_build_version(12, 0)]))})
    assert macho_audit.audit(app, (13, 0, 0), "arm64") == (1, [])
    assert macho_audit.audit(app, (13, 0, 0), "x86_64")[1] == ["lib.dylib: needs macOS 14.0.0"]


def test_a_binary_for_the_other_architecture_is_named(tmp_path):
    app = _bundle(tmp_path, {"Contents/Frameworks/helper": _thin(X86_64, [_version_min(10, 9)])})
    count, problems = macho_audit.audit(app, (13, 0, 0), "arm64")
    assert problems == ["Contents/Frameworks/helper: built for x86_64, not arm64"]


@pytest.mark.skipif(os.name == "nt", reason="creating symlinks needs a privilege on Windows")
def test_symlinks_are_not_counted_twice(tmp_path):
    """BUNDLE links every file in Contents/Frameworks into Contents/Resources
    and back; only the real file is a binary to check."""
    app = _bundle(tmp_path, {"Contents/Frameworks/lib.dylib": _thin(ARM64, [_build_version(11, 0)])})
    (app / "Contents" / "Resources").mkdir()
    (app / "Contents" / "Resources" / "lib.dylib").symlink_to("../Frameworks/lib.dylib")
    (app / "Contents" / "Resources" / "Frameworks").symlink_to("../Frameworks")
    assert macho_audit.audit(app, (13, 0, 0), "arm64") == (1, [])


def test_an_empty_or_wrong_directory_is_an_error_not_a_pass(tmp_path, capsys):
    (tmp_path / "empty.app").mkdir()
    assert macho_audit.main([str(tmp_path / "empty.app"), "--max-macos", "13.0", "--arch", "arm64"]) == 2
    assert macho_audit.main([str(tmp_path / "missing.app"), "--max-macos", "13.0", "--arch", "arm64"]) == 2
    assert macho_audit.main([str(tmp_path)]) == 2
    capsys.readouterr()


def test_versions_parse_with_one_to_three_parts():
    assert macho_audit.parse_version("13") == (13, 0, 0)
    assert macho_audit.parse_version("13.0") == (13, 0, 0)
    assert macho_audit.parse_version("10.15.7") == (10, 15, 7)
