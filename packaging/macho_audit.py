"""Check every binary in a macOS .app: built for the package's architecture,
and for no newer macOS than the package promises.

Info.plist's LSMinimumSystemVersion is only a promise. What decides whether
the app starts on macOS 13 is the minimum version recorded in each Mach-O
file, and one library built for macOS 14 is enough to crash on import there
-- on a build machine running macOS 15 nothing would show. pip is the usual
source: scipy 1.17.1 publishes a macOS 12 wheel AND a macOS 14 wheel, and
pip on a macOS 15 runner prefers the newer one (packaging/ci/macos-build.sh
caps the download for that reason). The Python interpreter and any library
PyInstaller picks up from the build machine are not capped by anything, so
the finished bundle is measured here.

Reads the Mach-O headers directly: no otool, no macholib, and so testable
on any OS (labeling_tool/tests/test_macho_audit.py).

    python packaging/macho_audit.py dist/LM_LabelingTool.app --max-macos 13.0 --arch arm64
"""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass
from pathlib import Path

FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF
MH_MAGIC_64 = 0xFEEDFACF
MH_MAGIC_32 = 0xFEEDFACE
LC_VERSION_MIN_MACOSX = 0x24
LC_BUILD_VERSION = 0x32
PLATFORM_MACOS = 1
CPU_ARCHES = {0x01000007: "x86_64", 0x0100000C: "arm64", 0x00000007: "i386"}
# A Java .class file starts with the same four bytes as a fat Mach-O; its
# next field (the class version, 45 and up) would read as that many slices.
MAX_FAT_SLICES = 16


@dataclass(frozen=True)
class Slice:
    """One architecture of one binary. minos is None when the file records
    no minimum macOS version (or one for another platform)."""
    arch: str
    minos: tuple[int, int, int] | None


def _decode_version(value: int) -> tuple[int, int, int]:
    return value >> 16, (value >> 8) & 0xFF, value & 0xFF


def _parse_thin(data: bytes, offset: int) -> Slice | None:
    if len(data) < offset + 28:
        return None
    magic = struct.unpack_from("<I", data, offset)[0]
    if magic == MH_MAGIC_64:
        header_size = 32
    elif magic == MH_MAGIC_32:
        header_size = 28
    else:
        return None
    cputype, _sub, _filetype, ncmds, sizeofcmds = struct.unpack_from("<5I", data, offset + 4)
    arch = CPU_ARCHES.get(cputype, f"cpu-{cputype:#x}")
    pos = offset + header_size
    end = min(len(data), pos + sizeofcmds)
    minos = None
    for _ in range(ncmds):
        if pos + 8 > end:
            break
        cmd, cmdsize = struct.unpack_from("<2I", data, pos)
        if cmdsize < 8:
            break
        if cmd == LC_VERSION_MIN_MACOSX and pos + 12 <= end:
            minos = _decode_version(struct.unpack_from("<I", data, pos + 8)[0])
        elif cmd == LC_BUILD_VERSION and pos + 16 <= end:
            platform, version = struct.unpack_from("<2I", data, pos + 8)
            if platform == PLATFORM_MACOS:
                minos = _decode_version(version)
        pos += cmdsize
    return Slice(arch, minos)


def parse_macho(data: bytes) -> list[Slice]:
    """Every architecture slice in `data`; [] when it is not a Mach-O file."""
    if len(data) < 8:
        return []
    magic, count = struct.unpack_from(">2I", data, 0)
    if magic not in (FAT_MAGIC, FAT_MAGIC_64):
        thin = _parse_thin(data, 0)
        return [thin] if thin else []
    if not 0 < count <= MAX_FAT_SLICES:
        return []
    slices = []
    for index in range(count):
        if magic == FAT_MAGIC:
            entry = 8 + index * 20
            if entry + 20 > len(data):
                return []
            offset = struct.unpack_from(">I", data, entry + 8)[0]
        else:
            entry = 8 + index * 32
            if entry + 32 > len(data):
                return []
            offset = struct.unpack_from(">Q", data, entry + 8)[0]
        thin = _parse_thin(data, offset)
        if thin is None:
            return []
        slices.append(thin)
    return slices


def parse_version(text: str) -> tuple[int, int, int]:
    parts = [int(p) for p in text.split(".")]
    if not 1 <= len(parts) <= 3:
        raise ValueError(f"not a macOS version: {text!r}")
    return tuple(parts + [0] * (3 - len(parts)))


def iter_binaries(bundle: Path):
    """(relative path, slices) for every Mach-O file in the bundle. Symlinks
    are skipped: a .app cross-links each file into a second tree, and the
    real file is visited where it lives."""
    root = Path(bundle)
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        slices = parse_macho(path.read_bytes())
        if slices:
            yield path.relative_to(root).as_posix(), slices


def audit(bundle: Path, max_macos: tuple[int, int, int], arch: str) -> tuple[int, list[str]]:
    """(number of binaries, problems). A problem is a binary that needs a
    newer macOS than max_macos, or that cannot run on `arch`."""
    count, problems = 0, []
    for rel, slices in iter_binaries(bundle):
        count += 1
        mine = [s for s in slices if s.arch == arch]
        if not mine:
            problems.append(f"{rel}: built for {'/'.join(s.arch for s in slices)}, not {arch}")
            continue
        for s in mine:
            if s.minos is not None and s.minos > max_macos:
                needs = ".".join(str(n) for n in s.minos)
                problems.append(f"{rel}: needs macOS {needs}")
    return count, problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 5 or args[1] != "--max-macos" or args[3] != "--arch":
        print("usage: macho_audit.py <bundle> --max-macos 13.0 --arch arm64|x86_64",
              file=sys.stderr)
        return 2
    bundle, max_text, arch = Path(args[0]), args[2], args[4]
    if not bundle.is_dir():
        print(f"no such bundle: {bundle}", file=sys.stderr)
        return 2
    count, problems = audit(bundle, parse_version(max_text), arch)
    if count == 0:
        # Pointing at the wrong directory must not read as a clean bill.
        print(f"no Mach-O files under {bundle}", file=sys.stderr)
        return 2
    for line in problems:
        print(line)
    print(f"{count} binaries checked for {arch}, macOS {max_text} or older: "
          f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
