"""macOS: replace the installed .app with the one in a downloaded dmg.

A .app is signed as a whole, so nothing inside it may be changed and the
app-layer zip of Windows/Linux (labeling_tool.update.patch) cannot be used:
the whole bundle is swapped for a new one instead.

    1. hdiutil attach the (already SHA-256 verified) dmg on a private
       mount point, read-only and hidden from Finder
    2. ditto its LM_LabelingTool.app to a hidden name BESIDE the installed
       bundle -- same directory, same volume, so the swap is a rename
    3. verify the copy: codesign, the executable, build-info.json's version
    4. swap, keeping the old bundle as "<name>-previous.app"
    5. detach, remove the mount point (always, also on failure)
    6. the caller starts the new bundle with relaunch() and quits; the new
       version's cleanup() deletes the previous one at its next start

Until step 4 the installed app is not touched, so every earlier failure
leaves the user exactly where they were.

What a crash in step 4 can do
-----------------------------
The swap first tries renamex_np(RENAME_SWAP), which exchanges the two
bundles in one atomic step (APFS and HFS+): there is no moment without an
app. Where the volume cannot do that, it is two renames -- old out, new in
-- and the second failing moves the old one back. Between those two renames
(microseconds) a power cut or a kill leaves NO bundle at the installed
path. Nothing of ours runs at login, so startup cannot repair that by
itself: the Dock icon and Launchpad entry stop working. Both copies are
still complete on disk, and the previous version keeps a visible name for
this reason -- opening "LM_LabelingTool-previous.app" from the same folder
moves it back into place (restore_displaced) and starts it from there. The
same holds if the roll-back rename itself fails (ROLLBACK), which the
running app can still tell the user about.

The signature check proves the copy is intact, not who made it: the build
is ad-hoc signed (no Apple Developer account). Trust comes from the dmg's
SHA-256 in the release's SHA256SUMS.txt, checked before this module runs.
"""

from __future__ import annotations

import ctypes
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from xml.parsers.expat import ExpatError

from labeling_tool.update.checker import macos_version
from labeling_tool.update.version import read_build_info

# The bundle's name inside the dmg (packaging) -- the installed one may have
# been renamed by the user and keeps whatever name it has.
APP_NAME = "LM_LabelingTool.app"
EXECUTABLE = "LM_LabelingTool"
BACKUP_SUFFIX = "-previous"
STAGING_SUFFIX = ".update-new"

# Why an update cannot start here (preflight).
TRANSLOCATED = "translocated"     # Gatekeeper runs it from a random read-only path
DISK_IMAGE = "disk_image"         # opened straight from the mounted dmg
NOT_WRITABLE = "not_writable"     # this user may not change the folder
NO_BUNDLE = "no_bundle"           # not running from a .app at all
PREVIOUS_COPY = "previous_copy"   # the backup of an update, opened by hand

# Which step of install_dmg failed (MacUpdateError.reason).
MOUNT, COPY, VERIFY, VERSION, SWAP, ROLLBACK = (
    "mount", "copy", "verify", "version", "swap", "rollback")

# Generous: a slow disk must not turn into a failed update, but a hung tool
# must not hold the "installing" notice forever either.
_TIMEOUTS = {MOUNT: 300, COPY: 1800, VERIFY: 1800}
_RENAME_SWAP = 0x2                # <sys/stdio.h>


class MacUpdateError(Exception):
    """The update was not installed. Unless `reason` is ROLLBACK the
    installed app is untouched; for ROLLBACK, `path` is where it now is."""

    def __init__(self, reason: str, detail: str, path: Path | None = None):
        super().__init__(detail)
        self.reason, self.path = reason, path


def staging_path(bundle: Path) -> Path:
    """Where the new bundle is copied before the swap: hidden, so a half
    copied app never shows up in Finder or Launchpad."""
    bundle = Path(bundle)
    return bundle.with_name(f".{bundle.stem}{STAGING_SUFFIX}.app")


def backup_path(bundle: Path) -> Path:
    """Where the old bundle waits until the new version has started. Visible
    on purpose -- see the module docstring."""
    bundle = Path(bundle)
    return bundle.with_name(f"{bundle.stem}{BACKUP_SUFFIX}.app")


# -- preflight ------------------------------------------------------------------

def _can_write(folder: Path) -> bool:
    return os.access(folder, os.W_OK | os.X_OK)


def _is_read_only(folder: Path) -> bool:
    try:
        return bool(os.statvfs(folder).f_flag & os.ST_RDONLY)
    except (OSError, AttributeError):
        return False


def preflight(bundle: Path | None, can_write=_can_write,
              is_read_only=_is_read_only) -> str | None:
    """Why this install cannot update itself, or None when it can. Cheap:
    meant to run before the dmg is downloaded."""
    if bundle is None:
        return NO_BUNDLE
    bundle = Path(bundle)
    if "/AppTranslocation/" in bundle.as_posix():
        # Opened from Downloads or a dmg without being moved first: macOS
        # runs a shadow copy at a random read-only path, and replacing that
        # would update nothing the user can find again.
        return TRANSLOCATED
    if _displaced_from(bundle) is not None:
        # restore_displaced() left it alone, so a newer app sits at the
        # installed path; updating this copy would install the new version
        # under the backup's name.
        return PREVIOUS_COPY
    folder = bundle.parent
    if is_read_only(folder):
        return DISK_IMAGE
    if can_write(folder):
        return None
    return DISK_IMAGE if bundle.as_posix().startswith("/Volumes/") else NOT_WRITABLE


# -- install --------------------------------------------------------------------

def _run(runner, step: str, cmd: list[str]):
    """Run one tool; anything but exit code 0 fails `step`."""
    try:
        result = runner(cmd, capture_output=True, text=True, check=False,
                        timeout=_TIMEOUTS[step])
    except (OSError, subprocess.SubprocessError) as exc:
        raise MacUpdateError(step, f"{cmd[0]}: {type(exc).__name__}: {exc}") from exc
    if result.returncode != 0:
        output = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "").strip()
        raise MacUpdateError(step, f"{cmd[0]}: {output or f'exit code {result.returncode}'}")


def _remove(path: Path) -> None:
    """Delete a bundle if it is there; never raises."""
    try:
        shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


def _detach(runner, mount: Path) -> None:
    """Unmount, by force if the plain request is refused. Never raises: the
    volume is read-only and hidden, and a leftover mount ends at logout."""
    for extra in ([], ["-force"]):
        try:
            result = runner(["hdiutil", "detach", *extra, str(mount)],
                            capture_output=True, text=True, check=False, timeout=120)
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0:
            return


def _exchange(a: Path, b: Path) -> bool:
    """Swap two paths in one atomic step. False = not done (another OS, a
    volume without the feature): the caller falls back to two renames."""
    if sys.platform != "darwin":
        return False
    try:
        renamex_np = ctypes.CDLL(None, use_errno=True).renamex_np
        renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        renamex_np.restype = ctypes.c_int
        return renamex_np(os.fsencode(a), os.fsencode(b), _RENAME_SWAP) == 0
    except (OSError, AttributeError, ValueError):
        return False


def _fsync_dir(folder: Path) -> None:
    """Best effort: make the renames survive a power cut."""
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def verify_bundle(app: Path, version: str, runner=subprocess.run) -> None:
    """Raise unless `app` is an intact LM_LabelingTool.app of `version`."""
    _run(runner, VERIFY, ["codesign", "--verify", "--deep", "--strict", str(app)])
    if not (app / "Contents" / "MacOS" / EXECUTABLE).is_file():
        raise MacUpdateError(VERIFY, f"no {EXECUTABLE} executable in the package")
    found = read_build_info(app / "Contents" / "Resources").version
    if found != version:
        raise MacUpdateError(VERSION, f"the package is version {found}, expected {version}")
    needed, system = _minimum_macos(app), macos_version()
    if system and needed > system:
        raise MacUpdateError(
            VERSION, "the package needs macOS " + ".".join(map(str, needed)))


def _minimum_macos(app: Path) -> tuple[int, ...]:
    """LSMinimumSystemVersion of a .app; () when it names none."""
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            value = str(plistlib.load(f).get("LSMinimumSystemVersion", ""))
        return tuple(int(n) for n in value.split(".")) if value else ()
    except (OSError, ValueError, AttributeError, ExpatError):
        return ()


def _swap(bundle: Path, staging: Path, exchange) -> None:
    """Put `staging` at `bundle`, keeping the old one at backup_path()."""
    backup = backup_path(bundle)
    _remove(backup)
    if exchange(staging, bundle):
        try:
            os.rename(staging, backup)      # staging now holds the OLD bundle
        except OSError:
            pass                            # cleanup() knows both names
        return
    try:
        os.rename(bundle, backup)
    except OSError as exc:
        raise MacUpdateError(SWAP, f"{type(exc).__name__}: {exc}") from exc
    try:
        os.rename(staging, bundle)
    except OSError as exc:
        try:
            os.rename(backup, bundle)
        except OSError as undo:
            raise MacUpdateError(
                ROLLBACK, f"{type(exc).__name__}: {exc}; then {type(undo).__name__}: {undo}",
                path=backup) from exc
        raise MacUpdateError(SWAP, f"{type(exc).__name__}: {exc}") from exc


# Held while an update is installed or an earlier one's leftovers are deleted:
# both work on the same two names beside the app.
_FILES_IN_USE = threading.Lock()


def install_dmg(dmg: Path, bundle: Path, version: str, work_dir: Path | None = None,
                runner=subprocess.run, exchange=_exchange) -> None:
    """Replace `bundle` with the LM_LabelingTool.app of `dmg`, which must be
    version `version`. Raises MacUpdateError; see the module docstring for
    what is left on disk. Blocks for as long as the copy takes: call it off
    the UI thread."""
    with _FILES_IN_USE:
        _install_dmg(Path(dmg), Path(bundle), version, work_dir, runner, exchange)


def _install_dmg(dmg: Path, bundle: Path, version: str, work_dir, runner, exchange) -> None:
    staging = staging_path(bundle)
    mount = Path(tempfile.mkdtemp(prefix="mount-", dir=work_dir or dmg.parent))
    attached = keep_staging = False
    try:
        _run(runner, MOUNT, ["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen",
                             "-mountpoint", str(mount), str(dmg)])
        attached = True
        source = mount / APP_NAME
        if not source.is_dir():
            raise MacUpdateError(COPY, f"{APP_NAME} is not in {dmg.name}")
        _remove(staging)
        _run(runner, COPY, ["ditto", str(source), str(staging)])
        verify_bundle(staging, version, runner)
        try:
            _swap(bundle, staging, exchange)
        except MacUpdateError as exc:
            # Nothing is at the installed path: keep both copies.
            keep_staging = exc.reason == ROLLBACK
            raise
        # After an exchange whose tidy-up rename failed, the staging name
        # holds the old bundle this process still runs from.
        keep_staging = True
        _fsync_dir(bundle.parent)
    finally:
        if attached:
            _detach(runner, mount)
        try:
            os.rmdir(mount)     # rmdir, never rmtree: this may still be a volume
        except OSError:
            pass
        if not keep_staging:
            _remove(staging)


def relaunch(bundle: Path, runner=subprocess.run) -> bool:
    """Start a new instance of `bundle`; the caller quits. False = it did
    not start, and the user has to open it."""
    try:
        return runner(["open", "-n", str(bundle)], capture_output=True, text=True,
                      check=False, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# -- next start -----------------------------------------------------------------

def _displaced_from(bundle: Path) -> Path | None:
    """The installed path of a bundle that runs under its backup name."""
    if not bundle.stem.endswith(BACKUP_SUFFIX):
        return None
    return bundle.with_name(bundle.stem[:-len(BACKUP_SUFFIX)] + ".app")


def restore_displaced(bundle: Path) -> Path | None:
    """`bundle` is the running app. If it is the previous version of an
    update whose swap was cut short -- nothing sits at the installed path --
    move it back there and return that path: the caller must start it from
    there and exit, because this process's own paths are now stale. None in
    every other case. Never raises."""
    bundle = Path(bundle)
    home = _displaced_from(bundle)
    if home is None or home.exists():
        return None
    try:
        os.rename(bundle, home)
    except OSError:
        return None
    return home


def cleanup(bundle: Path) -> None:
    """`bundle` is the running app: delete what an update left beside it
    (the previous version, a copy that never got installed). Never raises.

    A previous version that is running does nothing here -- it must not
    delete the app that replaced it. Nor does it run into an update being
    installed; the next start cleans up after both."""
    bundle = Path(bundle)
    if _displaced_from(bundle) is not None:
        return
    if not _FILES_IN_USE.acquire(blocking=False):
        return
    try:
        for leftover in (backup_path(bundle), staging_path(bundle)):
            if leftover.exists():
                _remove(leftover)
    finally:
        _FILES_IN_USE.release()
