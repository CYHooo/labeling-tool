"""Keep the Windows and Linux build locks from drifting apart.

Two locks are unavoidable: PyInstaller's Windows-only build dependencies
cannot be installed on Linux, and vice versa. But once the files are
separate, upgrading a package on one side and forgetting the other makes
the two platforms differ in ways nobody decided on -- and the symptom
surfaces months later as a bug that reproduces on one platform only.

So every package present in both locks must pin the same version, every
package present in only one must be listed in PLATFORM_ONLY with a reason,
and the rare package that is legitimately pinned to different versions on
each platform (an upstream release split, not drift) must be listed in
VERSION_MAY_DIFFER with a reason. Enforced by
labeling_tool/tests/test_lock_parity.py.

The two macOS locks (build-lock-macos-arm64.txt, build-lock-macos-x86_64.txt)
are held to the Linux lock by compare_macos(): the same versions, plus what
only a macOS build needs.
"""

from __future__ import annotations

import re

_REQ = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*==\s*(\S+)\s*$")

# Packages that legitimately exist on one platform only. The key is the
# lowercased package name; the value says why, in enough detail to audit.
PLATFORM_ONLY: dict[str, str] = {
    "pefile": "PyInstaller reads PE headers only when building for Windows.",
    "pywin32-ctypes": "PyInstaller uses it for Windows version resources and "
                      "code signing; there is no Linux equivalent.",
    "colorama": "Only needed to translate ANSI escape codes for Windows "
                "terminals; Linux terminals already support ANSI natively.",
    "pyreadline3": "A readline reimplementation for Windows, which has no "
                   "native readline; Linux's CPython is built against the "
                   "system readline/libedit directly.",
}

# Packages that are present on BOTH platforms but can never be pinned to the
# same version, because the upstream project ships separate version lines
# per platform rather than one version for both. The key is the lowercased
# package name; the value says why, in enough detail to audit.
VERSION_MAY_DIFFER: dict[str, str] = {
    "pyqt5-qt5": "PyPI's Windows wheels for this package stop at 5.15.2 "
                "while the Linux wheels continue to 5.15.19 and beyond; "
                "upstream publishes the two platforms on different version "
                "lines, so there is no shared version to pin to.",
}


# Needed to BUILD on macOS and nowhere else.
MACOS_ONLY: dict[str, str] = {
    "macholib": "PyInstaller reads and rewrites Mach-O headers with it and "
                "declares the dependency for sys_platform == 'darwin' only.",
}


def parse_lock(text: str) -> dict[str, str]:
    """{lowercased package name: pinned version} for every `name==version`."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = _REQ.match(line)
        if m:
            out[m.group(1).lower()] = m.group(2)
    return out


def compare(win_text: str, linux_text: str) -> list[str]:
    """Every parity violation between the two locks; empty means they agree."""
    win, linux = parse_lock(win_text), parse_lock(linux_text)
    problems: list[str] = []
    for name in sorted(set(win) & set(linux)):
        if win[name] != linux[name]:
            if name in VERSION_MAY_DIFFER:
                continue
            problems.append(
                f"{name}: windows pins {win[name]}, linux pins {linux[name]} "
                f"-- sync them, or the platforms differ")
    for name in sorted(set(win) ^ set(linux)):
        if name in PLATFORM_ONLY:
            continue
        side = "windows" if name in win else "linux"
        problems.append(
            f"{name}: only in the {side} lock and not declared in "
            f"lock_parity.PLATFORM_ONLY -- add it there with a reason, or "
            f"pin it on both sides")
    return problems


def compare_macos(linux_text: str, mac_text: str) -> list[str]:
    """Every way a macOS lock departs from the Linux lock without a declared
    reason; empty means it is the Linux lock for macOS."""
    linux, mac = parse_lock(linux_text), parse_lock(mac_text)
    problems: list[str] = []
    for name in sorted(mac):
        if name in PLATFORM_ONLY:
            problems.append(f"{name}: declared in PLATFORM_ONLY as a Windows- or "
                            f"Linux-only package, but the macOS lock pins it")
        elif name in MACOS_ONLY:
            continue
        elif name not in linux:
            problems.append(
                f"{name}: only in the macOS lock and not declared in "
                f"lock_parity.MACOS_ONLY -- add it there with a reason, or pin "
                f"it in build-lock-linux.txt as well")
        elif linux[name] != mac[name]:
            problems.append(
                f"{name}: linux pins {linux[name]}, macos pins {mac[name]} "
                f"-- sync them, or the platforms differ")
    for name in sorted(set(linux) - set(mac)):
        if name in PLATFORM_ONLY:
            continue
        problems.append(
            f"{name}: in the linux lock but missing from the macOS "
            f"lock -- pin it, or declare why macOS does not need it")
    for name in sorted(set(MACOS_ONLY) - set(mac)):
        problems.append(f"{name}: missing from the macOS lock; {MACOS_ONLY[name]}")
    return problems
