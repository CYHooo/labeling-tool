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
are held to the Linux lock by compare_macos(): the same versions, minus what
has no macOS build and -- for the `production` variant on Intel -- minus the
few-shot stack.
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
    "triton": "Pulled in by torch's Linux cu124 wheel as the GPU kernel "
              "compiler; the Windows cu124 wheel bundles the equivalent "
              "functionality internally instead of depending on triton.",
    "nvidia-cublas-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                          "runtime as separate pip packages; the Windows "
                          "cu124 wheel bundles the same libraries inside "
                          "itself instead, so there is no package to pin.",
    "nvidia-cuda-cupti-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                              "runtime as separate pip packages; the Windows "
                              "cu124 wheel bundles the same libraries inside "
                              "itself instead, so there is no package to pin.",
    "nvidia-cuda-nvrtc-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                              "runtime as separate pip packages; the Windows "
                              "cu124 wheel bundles the same libraries inside "
                              "itself instead, so there is no package to pin.",
    "nvidia-cuda-runtime-cu12": "torch's Linux cu124 wheel depends on the "
                                "CUDA runtime as separate pip packages; the "
                                "Windows cu124 wheel bundles the same "
                                "libraries inside itself instead, so there "
                                "is no package to pin.",
    "nvidia-cudnn-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                         "runtime as separate pip packages; the Windows "
                         "cu124 wheel bundles the same libraries inside "
                         "itself instead, so there is no package to pin.",
    "nvidia-cufft-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                         "runtime as separate pip packages; the Windows "
                         "cu124 wheel bundles the same libraries inside "
                         "itself instead, so there is no package to pin.",
    "nvidia-curand-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                          "runtime as separate pip packages; the Windows "
                          "cu124 wheel bundles the same libraries inside "
                          "itself instead, so there is no package to pin.",
    "nvidia-cusolver-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                            "runtime as separate pip packages; the Windows "
                            "cu124 wheel bundles the same libraries inside "
                            "itself instead, so there is no package to pin.",
    "nvidia-cusparse-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                            "runtime as separate pip packages; the Windows "
                            "cu124 wheel bundles the same libraries inside "
                            "itself instead, so there is no package to pin.",
    "nvidia-nccl-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                        "runtime as separate pip packages; the Windows "
                        "cu124 wheel bundles the same libraries inside "
                        "itself instead, so there is no package to pin.",
    "nvidia-nvjitlink-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                             "runtime as separate pip packages; the Windows "
                             "cu124 wheel bundles the same libraries inside "
                             "itself instead, so there is no package to pin.",
    "nvidia-nvtx-cu12": "torch's Linux cu124 wheel depends on the CUDA "
                        "runtime as separate pip packages; the Windows "
                        "cu124 wheel bundles the same libraries inside "
                        "itself instead, so there is no package to pin.",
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

# Installed only for the few-shot tool (torch, torchvision and sam2, and what
# nothing else in the build needs). The `production` variant -- the Intel Mac
# package -- leaves all of it out: PyPI's last torch wheel for Intel Macs is
# 2.2.2 and this project pins 2.5.1. A package the labeling tool needs too
# (numpy, pillow, sympy for onnxruntime, networkx for scikit-image, PyYAML
# for responses) does NOT belong here.
FEWSHOT_ONLY: dict[str, str] = {
    "torch": "The few-shot tool's model runtime; no 2.5.1 wheel for Intel Macs.",
    "torchvision": "Image transforms for sam2; versioned in step with torch.",
    "filelock": "Required by torch only (its download cache lock).",
    "fsspec": "Required by torch only (remote file access).",
    "jinja2": "Required by torch only (code generation templates).",
    "markupsafe": "Required by jinja2 only, which only torch requires.",
    "typing_extensions": "Required by torch and iopath only at this Python version.",
    "hydra-core": "Required by sam2 only: it builds its models from hydra configs.",
    "omegaconf": "Required by hydra-core only.",
    "antlr4-python3-runtime": "Required by hydra-core and omegaconf only (their "
                              "config grammar).",
    "iopath": "Required by sam2 only (checkpoint path handling).",
    "portalocker": "Required by iopath only.",
    "tqdm": "Required by sam2 and iopath only (progress bars).",
}

# torch's Windows and Linux wheels come from the PyTorch CUDA index and carry
# a "+cu124" local label; the macOS wheels come from PyPI and carry none. The
# release is the same, so for these packages only the label may differ.
LOCAL_LABEL_MAY_DIFFER: dict[str, str] = {
    "torch": "2.5.1+cu124 (CUDA build) on Windows/Linux, plain 2.5.1 on macOS, "
             "where there is no CUDA and PyPI's wheel is the only build.",
    "torchvision": "0.20.1+cu124 on Windows/Linux, plain 0.20.1 on macOS, in "
                   "step with torch.",
}

MACOS_VARIANTS = ("full", "production")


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


def _same_version(name: str, linux_version: str, mac_version: str) -> bool:
    if linux_version == mac_version:
        return True
    if name in LOCAL_LABEL_MAY_DIFFER:
        return linux_version.split("+")[0] == mac_version
    return False


def compare_macos(linux_text: str, mac_text: str, variant: str) -> list[str]:
    """Every way a macOS lock departs from the Linux lock without a declared
    reason; empty means it is the Linux lock for macOS.

    `variant` is the build the lock is for: "full" (Apple Silicon) must
    carry the few-shot stack, "production" (Intel) must carry none of it."""
    if variant not in MACOS_VARIANTS:
        raise ValueError(f"unknown variant: {variant!r}")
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
        elif not _same_version(name, linux[name], mac[name]):
            problems.append(
                f"{name}: linux pins {linux[name]}, macos pins {mac[name]} "
                f"-- sync them, or the platforms differ")
        elif variant == "production" and name in FEWSHOT_ONLY:
            problems.append(f"{name}: part of the few-shot stack "
                            f"(lock_parity.FEWSHOT_ONLY), which a production "
                            f"lock must not carry")
    for name in sorted(set(linux) - set(mac)):
        if name in PLATFORM_ONLY:
            continue
        if variant == "production" and name in FEWSHOT_ONLY:
            continue
        problems.append(
            f"{name}: in the linux lock but missing from the macOS {variant} "
            f"lock -- pin it, or declare why macOS does not need it")
    for name in sorted(set(MACOS_ONLY) - set(mac)):
        problems.append(f"{name}: missing from the macOS lock; {MACOS_ONLY[name]}")
    return problems
