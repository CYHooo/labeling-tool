"""Qt front end for the updater: background check, prompt, download, hand-off.

Two kinds of update (checker.UpdateInfo.kind):
  * "app"  -- a zip of our own code, a few MB. Downloaded in the background
              into a verified cache as soon as it is found, then offered;
              accepting applies it (patch.apply_patch) and restarts.
  * "full" -- the Setup exe / the deb, 1.5 GB or more, needed when the
              runtime layer changed. Downloaded only once the user agrees,
              then handed to the installer.

macOS only ever gets "full": its dmg, which replaces the whole .app
(labeling_tool.update.mac, _install_mac below).

Three moments look for an update. At start-up and every four hours the
update is offered ("later" and "skip this version" are possible). At
sign-in it is required (require_update_at_sign_in): the jobs page opens only
on the newest version -- unless the check or the install fails, which never
keeps a user out.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
import threading
from pathlib import Path

from PyQt5 import sip
from PyQt5.QtCore import QEventLoop, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QMessageBox, QProgressDialog,
)

from labeling_tool.core import app_paths, net_download
from labeling_tool.core.i18n import tr
from labeling_tool.logging_setup import vlog
from labeling_tool.update import checker, installer, mac, patch, state
from labeling_tool.update.version import read_build_info

UPDATE, LATER, SKIP = "update", "later", "skip"

# Threads started by check_for_updates() need an owner independent of what
# the caller does with the returned value (app.py's startup check discards
# it entirely) - otherwise CPython can drop the last reference to a running
# QThread and Qt aborts with "QThread: Destroyed while thread is still
# running". Every thread we start is kept here until its `finished` signal
# fires, then it is released and scheduled for deletion.
_RUNNING_CHECKS: set[QThread] = set()

# An update found while a session window was open. Prompting then would mean
# quitting under the user's unsaved work, so it waits here until the session
# ends and prompt_pending_update() offers it. (update info, state home)
_PENDING: list[tuple[object, Path | None]] = []

# The one periodic-check QTimer, kept alive for the app's lifetime.
_PERIODIC: list = []

# True while an update prompt (or its download / apply) is on screen, so a
# periodic check firing inside that modal loop does not stack a second one.
_PROMPTING: list[bool] = []

# The sign-in page waiting for the answer of a check (at most one). While it
# waits, every result goes to it and not to the optional prompt.
_GATE: list["_SignInGate"] = []

# What the user backed out of during the install now running ("download" /
# "password"). The install functions answer False for "failed" and for
# "cancelled" alike; the sign-in has to tell them apart.
_CANCELLED: list[str] = []

# How the sign-in check ended (the callback's argument).
PROCEED, STAY, QUIT = "proceed", "stay", "quit"

# Longest wait for the check at sign-in before the user is let in.
SIGN_IN_CHECK_MS = 10_000

_MB = 1024 * 1024


class UpdateCheckThread(QThread):
    """Look for an update off the UI thread; emits UpdateInfo, None, or the
    exception that made the check fail (the caller decides whether a failure
    is worth reporting - see check_for_updates._on_found)."""
    found = pyqtSignal(object)

    # Bounds the worst case of a hung proxy / dead network so
    # wait_for_checks() at shutdown has a predictable ceiling.
    CHECK_TIMEOUT = 5

    def __init__(self, current_version: str, variant: str,
                 runtime: str | None = None, parent=None):
        super().__init__(parent)
        self._version, self._variant = current_version, variant
        self._runtime = runtime

    def run(self):
        try:
            self.found.emit(checker.find_update(
                self._version, self._variant, timeout=self.CHECK_TIMEOUT,
                runtime=self._runtime))
        except Exception as exc:  # noqa: BLE001 - reporting is the caller's call
            vlog().info("update check failed: %s: %s", type(exc).__name__, exc)
            self.found.emit(exc)


class UpdateDownloadThread(QThread):
    """Fetch an app-layer zip into the cache off the UI thread; emits the
    zip's path, or the exception that stopped it (logged here: a failed
    background download is never shown, the next check retries)."""
    done = pyqtSignal(object)

    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.info = info
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        """Stop at the next downloaded chunk (see wait_for_checks)."""
        self._cancelled.set()

    def run(self):
        try:
            self.done.emit(ensure_downloaded(
                self.info, progress=lambda done, total: not self._cancelled.is_set()))
        except Exception as exc:  # noqa: BLE001 - network / disk / checksum
            vlog().info("update download failed: %s: %s", type(exc).__name__, exc)
            self.done.emit(exc)


def wait_for_checks(msec: int = 3000) -> None:
    """Block until every running check/download thread finishes (or the
    timeout hits).

    Call this before the process exits: dropping the last reference to a
    QThread that is still running aborts with "QThread: Destroyed while
    thread is still running". A download still running after `msec` is
    cancelled and waited for once more; the zip is fetched again next time.
    """
    for thread in list(_RUNNING_CHECKS):
        if not thread.wait(msec) and isinstance(thread, UpdateDownloadThread):
            thread.cancel()
            thread.wait(msec)


def prompt_pending_update() -> bool:
    """Offer an update that was found while a session was open.

    Call once the session's event loop has returned -- its window closed
    through closeEvent, so the work is saved. Also finishes a check that is
    still in flight: its result is a queued signal, and with no event loop
    running it would otherwise never be delivered. True = installer started.
    """
    wait_for_checks()
    QApplication.processEvents()
    if not _PENDING:
        return False
    found, home = _PENDING.pop()
    _PENDING.clear()
    return prompt_and_install(None, found, home)


def _session_in_progress() -> bool:
    """True once the labeling window is open.

    The login dialog is a QDialog; ViewerMainWindow is a QMainWindow. Used to avoid prompting to
    install (and therefore calling QApplication.quit()) once the user has an
    active session with unsaved work, even if the found signal arrives late.
    """
    app = QApplication.instance()
    if app is None:
        return False
    return any(isinstance(w, QMainWindow) and w.isVisible()
              for w in app.topLevelWidgets())


def prompt_text(info) -> str:
    """The body of the update prompt.

    Extracted from _ask so it can be tested without building a QMessageBox
    (a modal box under offscreen Qt hangs the suite). The warning hangs off
    `kind`, not the variant: a full reinstall is needed when the runtime
    layer changed, which is what kind == "full" means. A zip ("app") is
    already downloaded when this is shown, so it gets no download size."""
    text = tr("update_available", version=info.version)
    if info.kind == "full":
        text += tr("update_download_size", size=info.total_size // (1024 * 1024))
        if not checker.is_mac():
            # macOS takes the whole dmg every time: "the runtime changed"
            # would be untrue there.
            text += tr("update_full_warning")
    return text


_MD_HEADING = re.compile(r"(?m)^#{1,6}[ \t]+")
_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")


def plain_notes(notes: str) -> str:
    """Release notes as the dialog's plain text shows them: Markdown heading
    and bold markers dropped (the tag message is written for the GitHub
    page), list dashes kept."""
    return _MD_BOLD.sub(r"\1", _MD_HEADING.sub("", str(notes or "")))


def _ask(parent, info) -> str:
    """The three-button prompt; returns UPDATE / LATER / SKIP.

    The notes are shown whole: checker.extract_notes already cut the
    release body down to its change-notes section."""
    if info.kind == "app":
        # Already downloaded and verified: accepting just restarts.
        informative = tr("update_ready_informative", notes=plain_notes(info.notes))
        update_label = tr("update_btn_restart")
    else:
        informative = tr("update_informative", notes=plain_notes(info.notes))
        update_label = tr("update_btn_update")
    box = QMessageBox(parent)
    box.setWindowTitle(tr("update_title"))
    box.setIcon(QMessageBox.Information)
    # A release body is untrusted remote text: PlainText keeps AutoText from
    # rendering it as rich text (which could otherwise fetch remote images).
    box.setTextFormat(Qt.PlainText)
    box.setText(prompt_text(info))
    box.setInformativeText(informative)
    btn_update = box.addButton(update_label, QMessageBox.AcceptRole)
    box.addButton(tr("update_btn_later"), QMessageBox.RejectRole)
    btn_skip = box.addButton(tr("update_btn_skip"), QMessageBox.DestructiveRole)
    box.exec_()
    if box.clickedButton() is btn_update:
        return UPDATE
    return SKIP if box.clickedButton() is btn_skip else LATER


def prompt_and_install(parent, info, home: Path | None = None) -> bool:
    """Ask, then apply the zip / download + hand over the full installer.
    True = the update is under way (or done)."""
    _PROMPTING.append(True)
    try:
        choice = _ask(parent, info)
        if choice == SKIP:
            state.skip_version(info.version, home)
            return False
        if choice != UPDATE:
            # "Later" keeps a downloaded zip in the cache for next time.
            return False
        if info.kind == "app":
            return _install_zip(parent, info)
        return _install_full(parent, info)
    finally:
        _PROMPTING.pop()


def _progress_dialog(parent) -> QProgressDialog:
    bar = QProgressDialog(tr("update_progress_label"), tr("update_cancel"), 0, 100, parent)
    bar.setWindowTitle(tr("update_title"))
    bar.setWindowModality(Qt.ApplicationModal)
    bar.setMinimumDuration(0)
    bar.setValue(0)
    return bar


def _progress_callback(bar: QProgressDialog, total_size: int):
    def on_progress(done, total):
        bar.setValue(min(100, done * 100 // max(1, total_size)))
        bar.setLabelText(tr("update_progress_template",
                            done=done // _MB, total=total_size // _MB))
        QApplication.processEvents()
        return not bar.wasCanceled()
    return on_progress


def _releases_url() -> str:
    """Where a user downloads a package by hand."""
    return f"https://github.com/{checker.GITHUB_REPO}/releases/latest"


def _report_failure(parent, kind: str, exc) -> None:
    QMessageBox.critical(parent, tr("update_failed_title"),
                         tr("update_failed_msg", type=kind, exc=exc, url=_releases_url()))


def _install_zip(parent, info) -> bool:
    """Make sure the zip is in the cache (normally the background download
    already put it there, so no progress shows), then apply it."""
    bar = None if _is_cached(info) else _progress_dialog(parent)
    try:
        zip_path = ensure_downloaded(
            info, progress=None if bar is None else _progress_callback(bar, info.total_size))
    except net_download.DownloadCancelled:
        _CANCELLED.append("download")
        return False
    except Exception as exc:  # noqa: BLE001 - network / disk / checksum
        vlog().exception("update download failed")
        _report_failure(parent, type(exc).__name__, exc)
        return False
    finally:
        if bar is not None:
            bar.close()
    return apply_and_restart(parent, info, zip_path)


def _install_full(parent, info) -> bool:
    """Download the full installer, verify it and hand over."""
    if checker.is_mac():
        return _install_mac(parent, info)
    # A fresh directory per download avoids the TOCTOU on a fixed,
    # user-writable path and stops packages (1.5 GB or more) accumulating
    # forever under a single well-known name.
    cache_root = app_paths.user_cache_home()
    cache_root.mkdir(parents=True, exist_ok=True)
    target_dir = Path(tempfile.mkdtemp(prefix="update-", dir=cache_root))
    bar = _progress_dialog(parent)
    try:
        asset = info.assets[0]
        dest = target_dir / asset.name
        net_download.download_file(asset.url, dest, asset.sha256,
                                   progress=_progress_callback(bar, info.total_size))
        return _hand_over(parent, info, [dest], target_dir)
    except net_download.DownloadCancelled:
        _CANCELLED.append("download")
        return False
    except Exception as exc:  # noqa: BLE001 - network / disk / checksum / launch
        vlog().exception("update failed")
        _report_failure(parent, type(exc).__name__, exc)
        return False
    finally:
        bar.close()


def _hand_over(parent, info, paths, target_dir) -> bool:
    """Install what was downloaded. True = the update is under way."""
    if checker.current_platform() == checker.WINDOWS:
        # Windows cannot replace a running exe: hand over and exit.
        installer.launch_installer(paths[0], target_dir / "update.log")
        return True
    outcome, detail = installer.install_debs(paths)
    if outcome is installer.InstallOutcome.OK:
        QMessageBox.information(parent, tr("update_linux_restart_title"),
                                tr("update_linux_restart_msg"))
        return True
    if outcome is installer.InstallOutcome.CANCELLED:
        # The user dismissed the polkit dialog. Not an error.
        _CANCELLED.append("password")
        return False
    if outcome is installer.InstallOutcome.MISSING_DEPS:
        QMessageBox.warning(parent, tr("update_linux_deps_title"),
                            tr("update_linux_deps_msg", detail=detail))
        return False
    _report_failure(parent, "dpkg", detail)
    return False


# -- macOS: the whole .app, from the dmg ---------------------------------------

_MAC_BLOCKED = {
    mac.TRANSLOCATED: "update_mac_blocked_translocated",
    mac.DISK_IMAGE: "update_mac_blocked_disk_image",
    mac.NOT_WRITABLE: "update_mac_blocked_not_writable",
}


def _discard_download(target_dir: Path) -> None:
    """Delete a download directory's files and the directory itself. Not
    recursive on purpose: a dmg volume that refused to detach may still be
    mounted in a subdirectory, which then simply stays."""
    try:
        for child in target_dir.iterdir():
            if child.is_file():
                child.unlink(missing_ok=True)
        target_dir.rmdir()
    except OSError:
        pass


def _install_mac(parent, info) -> bool:
    """macOS full update. True = the new version is in place and (unless the
    user was told otherwise) starting; the caller quits this process.
    Never raises: this runs inside Qt slots, where an exception aborts."""
    try:
        return _install_mac_steps(parent, info)
    except Exception as exc:  # noqa: BLE001 - network / disk / anything unforeseen
        vlog().exception("update failed")
        _report_failure(parent, type(exc).__name__, exc)
        return False


def _install_mac_steps(parent, info) -> bool:
    bundle = app_paths.mac_bundle()
    # Before the download: an install that cannot be replaced should not
    # cost the user several hundred MB to find that out.
    blocked = mac.preflight(bundle)
    if blocked:
        vlog().info("update not possible from %s: %s", bundle, blocked)
        QMessageBox.warning(parent, tr("update_title"),
                            tr(_MAC_BLOCKED.get(blocked, "update_mac_blocked_other"),
                               url=_releases_url()))
        return False
    cache_root = app_paths.user_cache_home()
    cache_root.mkdir(parents=True, exist_ok=True)
    target_dir = Path(tempfile.mkdtemp(prefix="update-", dir=cache_root))
    try:
        asset = info.assets[0]
        dmg = target_dir / asset.name
        bar = _progress_dialog(parent)
        try:
            net_download.download_file(asset.url, dmg, asset.sha256,
                                       progress=_progress_callback(bar, info.total_size))
        except net_download.DownloadCancelled:
            _CANCELLED.append("download")
            return False
        finally:
            bar.close()
        try:
            # Mounting, copying and verifying take a while: off the UI
            # thread, behind the notice.
            _wait_off_ui_thread(
                parent, tr("update_mac_installing"),
                lambda: mac.install_dmg(dmg, bundle, info.version, work_dir=target_dir))
        except mac.MacUpdateError as exc:
            vlog().info("update install failed at %s: %s", exc.reason, exc)
            if exc.reason == mac.ROLLBACK:
                # The one failure that moved the installed app.
                QMessageBox.critical(parent, tr("update_failed_title"),
                                     tr("update_mac_rollback_failed_msg",
                                        name=exc.path.name, url=_releases_url()))
            else:
                QMessageBox.warning(parent, tr("update_failed_title"),
                                    tr("update_mac_failed_msg", detail=exc,
                                       url=_releases_url()))
            return False
    finally:
        _discard_download(target_dir)
    vlog().info("update %s installed; restarting", info.version)
    try:
        started = mac.relaunch(bundle)
    except Exception:  # noqa: BLE001 - the update is in place regardless
        vlog().exception("relaunch after update failed")
        started = False
    if not started:
        QMessageBox.information(parent, tr("update_title"), tr("update_mac_restart_msg"))
    return True


# -- app-layer zip: cache, apply, restart -------------------------------------

def cached_update_path(info) -> Path:
    return app_paths.user_cache_home() / "updates" / info.assets[0].name


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_cached(info) -> bool:
    path = cached_update_path(info)
    return path.is_file() and _sha256(path) == info.assets[0].sha256


def ensure_downloaded(info, progress=None) -> Path:
    """The verified update file, from the cache when it is already there.

    A partial or tampered cache entry is downloaded again; other cached
    updates (older versions, a stale .part) are removed."""
    path = cached_update_path(info)
    path.parent.mkdir(parents=True, exist_ok=True)
    for other in path.parent.iterdir():
        if other != path and other.is_file():
            other.unlink(missing_ok=True)
    if _is_cached(info):
        return path
    path.unlink(missing_ok=True)
    asset = info.assets[0]
    net_download.download_file(asset.url, path, asset.sha256, progress=progress)
    return path


def _installed_exe() -> Path:
    name = ("LM_LabelingTool.exe" if checker.current_platform() == checker.WINDOWS
            else "LM_LabelingTool")
    return app_paths.app_home() / name


class _BusyNotice(QProgressDialog):
    """Modal "working…" notice the user cannot dismiss: no cancel button,
    and Esc / the window manager's close are ignored. Closed with hide()."""

    def __init__(self, label: str, parent=None):
        super().__init__(label, "", 0, 0, parent)
        self.setCancelButton(None)
        self.setWindowTitle(tr("update_title"))
        self.setWindowModality(Qt.ApplicationModal)
        self.setMinimumDuration(0)

    def reject(self):                       # Esc
        pass

    def closeEvent(self, event):            # the window's close button
        event.ignore()


def _wait_off_ui_thread(parent, label: str, work):
    """Run work() on a worker thread and return its result (or re-raise its
    exception) while the UI keeps processing events, behind a modal notice
    that cannot be dismissed. Used for applying an update on both platforms.

    Linux's apply blocks for seconds (polkit password prompt, then the root
    swap with an fsync per file). Waited for on the UI thread, the window
    stopped answering the window manager's pings and GNOME offered to force
    quit it after its 5 s check-alive timeout.

    Events are pumped with processEvents rather than a nested QEventLoop: a
    quit request (e.g. session logout) ends every running event loop at
    once, and the wait would then block the UI thread after all. The root
    child cannot be stopped anyway, so the wait always lasts until it ends."""
    outcome: dict = {}

    def run():
        try:
            outcome["result"] = work()
        except BaseException as exc:  # noqa: BLE001 - handed back to the caller
            outcome["error"] = exc

    notice = _BusyNotice(label, parent)
    notice.show()
    worker = threading.Thread(target=run, name="update-apply", daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            QApplication.processEvents(QEventLoop.AllEvents, 50)
            worker.join(0.02)
    finally:
        notice.hide()
        notice.deleteLater()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["result"]


def apply_and_restart(parent, info, zip_path: Path) -> bool:
    """Apply a downloaded zip and relaunch. False = still on the old version.

    Windows: the install dir is user-writable, so this process swaps the
    files itself (a running exe can be renamed into the backup). Linux:
    /opt is root-owned, so the installed app does it as root via pkexec.
    Never raises: this runs inside Qt slots, where an exception aborts."""
    sha = info.assets[0].sha256
    exe = _installed_exe()
    if checker.current_platform() == checker.WINDOWS:
        try:
            # Off the UI thread behind the same notice as Linux: on the UI
            # thread the window showed nothing and froze until the restart.
            _wait_off_ui_thread(
                parent, tr("update_applying"),
                lambda: patch.apply_patch(zip_path, app_paths.app_home(), sha))
        except Exception as exc:  # noqa: BLE001 - PatchError, a locked file, ...
            vlog().exception("update apply failed")
            QMessageBox.warning(parent, tr("update_failed_title"),
                                tr("update_apply_failed_msg", exc=exc))
            return False
    else:
        try:
            outcome, detail = _wait_off_ui_thread(
                parent, tr("update_applying"),
                lambda: installer.apply_zip_linux(exe, zip_path, sha))
        except Exception as exc:  # noqa: BLE001 - this runs in a Qt slot
            vlog().exception("update apply failed")
            outcome, detail = installer.InstallOutcome.FAILED, str(exc)
        if outcome is installer.InstallOutcome.CANCELLED:
            vlog().info("update apply cancelled at the password prompt")
            _CANCELLED.append("password")
            return False  # the user dismissed the password dialog
        if outcome is not installer.InstallOutcome.OK:
            vlog().info("update apply failed: %s", detail)
            QMessageBox.warning(parent, tr("update_failed_title"),
                                tr("update_apply_failed_msg", exc=detail))
            return False
    vlog().info("update %s applied; restarting", info.version)
    try:
        subprocess.Popen([str(exe)], **installer.launch_and_exit_args())
    except OSError:
        # The update is in place; only the relaunch failed.
        vlog().exception("relaunch after update failed")
        QMessageBox.information(parent, tr("update_linux_restart_title"),
                                tr("update_linux_restart_msg"))
    QApplication.quit()
    return True


def _live(parent):
    """`parent`, or None once its C++ object is gone (see _on_found)."""
    if parent is not None and sip.isdeleted(parent):
        return None
    return parent


def _show_ready_status(version: str) -> None:
    for widget in QApplication.instance().topLevelWidgets():
        if isinstance(widget, QMainWindow) and widget.isVisible():
            widget.statusBar().showMessage(tr("update_ready_status", version=version))


def _sign_in_ahead() -> bool:
    """The sign-in page is on screen (LoginDialog.awaits_sign_in)."""
    app = QApplication.instance()
    return app is not None and any(
        w.isVisible() and getattr(w, "awaits_sign_in", False) is True
        for w in app.topLevelWidgets())


def _offer(parent, found, home) -> None:
    """Prompt now, or hold the update until the session ends."""
    if _PROMPTING or _sign_in_ahead():
        # Another box is open, or the user has yet to sign in, where this
        # version is required anyway: "later" and "skip" would mean nothing.
        vlog().info("update %s found; not offered now", found.version)
        return
    if _session_in_progress():
        # A session with unsaved work is already open. Quitting via
        # QApplication.quit() would bypass ViewerMainWindow.closeEvent
        # and lose it, so hold the update until the session ends:
        # app.py calls prompt_pending_update() after its window closes.
        vlog().info("update %s found mid-session; offering it on exit", found.version)
        _PENDING[:] = [(found, home)]
        if found.kind == "app":
            _show_ready_status(found.version)
        return
    if prompt_and_install(parent, found, home) and (
            checker.current_platform() == checker.WINDOWS or checker.is_mac()):
        # Windows: the installer (or the restarted app) replaces this
        # process, so quit now. macOS: the new .app is in place and
        # starting. Linux: a deb was installed in place and the user was
        # told to restart; a zip already restarted the app.
        QApplication.quit()


def _download_then_offer(parent, found, home, force: bool) -> None:
    """Download an app-layer zip in the background, then _offer it.

    A failed download stays silent (logged by the thread) unless the user
    asked for this check. The thread is owned by _RUNNING_CHECKS exactly
    like a check thread, so wait_for_checks() covers it at shutdown."""
    thread = UpdateDownloadThread(found)

    def _on_done(result):
        gate = _waiting_gate()
        if gate is not None:
            # The sign-in asks first and fetches (again, if this failed) in
            # front of the user.
            gate.deliver(found)
            return
        if isinstance(result, Exception):
            if force:
                _report_failure(_live(parent), type(result).__name__, result)
            return
        _offer(_live(parent), found, home)

    def _on_finished():
        _RUNNING_CHECKS.discard(thread)
        thread.deleteLater()

    thread.done.connect(_on_done)
    thread.finished.connect(_on_finished)
    _RUNNING_CHECKS.add(thread)
    thread.start()


def check_for_updates(parent, *, force: bool = False, home: Path | None = None):
    """Start a background check. Returns the thread, or None when skipped."""
    info = read_build_info()
    if not info.is_release_build:
        if force:
            QMessageBox.information(parent, tr("update_title"), tr("update_dev_build_msg"))
        return None
    if _RUNNING_CHECKS:
        # Never run two checks at once: two writers into the same download
        # dir, a second prompt nested over the modal progress dialog, and
        # twice the unauthenticated GitHub API calls against a 60/hr/IP quota.
        if force:
            QMessageBox.information(parent, tr("update_title"), tr("update_checking_msg"))
        return None
    # Deliberately not Qt-parented to `parent`: Qt would then destroy this
    # QThread automatically if that widget is destroyed first (e.g. the
    # login dialog is recreated every loop iteration in app.py), which is
    # exactly the "destroyed while still running" crash this module must
    # avoid. Lifetime is owned by _RUNNING_CHECKS/_on_finished instead.
    thread = UpdateCheckThread(info.version, info.variant, info.runtime)

    def _on_found(found):
        # The found signal is a queued cross-thread connection, so this can
        # run well after the caller moved on - e.g. app.py recreates the
        # login dialog on every loop iteration, so `parent` may already be a
        # destroyed C++ object by the time this fires. A parentless message
        # box is fine; a dangling pointer is not.
        box_parent = _live(parent)
        state.mark_checked(home)
        if isinstance(found, Exception):
            vlog().info("update check failed: %s: %s", type(found).__name__, found)
        elif found is None:
            vlog().info("update check: up to date (%s)", info.version)
        else:
            vlog().info("update check: %s -> %s (%s)", info.version, found.version, found.kind)
        gate = _waiting_gate()
        if gate is not None:
            # A sign-in is waiting for exactly this answer: it asks its own
            # question (a skipped version included), so nothing is offered
            # here on top of it.
            gate.deliver(found)
            return
        if isinstance(found, Exception):
            # Silent by default (offline/rate-limited networks are routine);
            # a forced check must not lie by reporting "up to date" instead.
            if force:
                QMessageBox.warning(
                    box_parent, tr("update_check_failed_title"),
                    tr("update_check_failed_msg", type=type(found).__name__, exc=found,
                       url=f"https://github.com/{checker.GITHUB_REPO}/releases/latest"))
            return
        if found is None:
            if force:
                QMessageBox.information(box_parent, tr("update_title"),
                                        tr("update_uptodate_msg"))
            return
        if not force and state.load(home).skipped_version == found.version:
            return
        if found.kind == "app":
            # A few MB: fetch it now, offer it once it is verified on disk.
            _download_then_offer(parent, found, home, force)
            return
        _offer(box_parent, found, home)

    def _on_finished():
        _RUNNING_CHECKS.discard(thread)
        thread.deleteLater()

    thread.found.connect(_on_found)
    thread.finished.connect(_on_finished)
    _RUNNING_CHECKS.add(thread)
    thread.start()
    return thread


# -- sign-in: the newest version is required -----------------------------------

def _waiting_gate():
    return _GATE[0] if _GATE else None


def _ask_required(parent, info) -> bool:
    """The question at sign-in: update, or stay signed out. No "later" and
    no "skip" -- True = update. Closing the box is a cancel."""
    box = QMessageBox(parent)
    box.setWindowTitle(tr("update_title"))
    box.setIcon(QMessageBox.Information)
    # the notes are remote text: see _ask
    box.setTextFormat(Qt.PlainText)
    box.setText(prompt_text(info))
    box.setInformativeText(tr("update_required_informative", notes=plain_notes(info.notes)))
    btn_update = box.addButton(tr("update_btn_required"), QMessageBox.AcceptRole)
    btn_cancel = box.addButton(tr("update_cancel"), QMessageBox.RejectRole)
    box.setDefaultButton(btn_update)
    box.setEscapeButton(btn_cancel)
    box.exec_()
    return box.clickedButton() is btn_update


def _check_failure_reason(exc) -> str:
    """Plain words for why the look at the release page failed; the raw
    error is in the log (UpdateCheckThread.run)."""
    # urllib's errors, socket timeouts and DNS failures are all OSErrors
    return tr("update_reason_network" if isinstance(exc, (OSError, TimeoutError))
              else "update_reason_other")


class _SignInGate:
    """One sign-in waiting to hear whether a newer version exists.

    Ends exactly once, through `on_done`:
      PROCEED  open the jobs page (up to date, or the check / the install
               failed -- said so first; nobody is locked out by a failure)
      STAY     the user chose not to update: back to the sign-in page
      QUIT     the update is installed or installing: the app has to close
    """

    def __init__(self, parent, on_done, home: Path | None):
        self._parent, self._on_done, self._home = parent, on_done, home
        self._over = False
        # A hung check must not hold the sign-in. The check itself runs on
        # a thread, so the window stays alive while this counts.
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.setInterval(SIGN_IN_CHECK_MS)
        self._timer.timeout.connect(self._on_timeout)

    def start(self) -> None:
        _GATE[:] = [self]
        self._timer.start()

    def _close(self) -> bool:
        """Stop waiting. False when this gate was over already."""
        if self._over:
            return False
        self._over = True
        self._timer.stop()
        if self in _GATE:
            _GATE.remove(self)
        return True

    def abandon(self) -> None:
        """The sign-in page went away: no callback. A result still on its
        way is then an ordinary check's result (offered, not required)."""
        self._close()

    def _on_timeout(self) -> None:
        if not self._close():
            return
        vlog().info("update check at sign-in: no answer in %d ms", SIGN_IN_CHECK_MS)
        self._tell_check_failed(TimeoutError("no answer"))
        self._on_done(PROCEED)

    def _tell_check_failed(self, exc) -> None:
        # A late answer must not put the optional prompt on top of this box.
        _PROMPTING.append(True)
        try:
            QMessageBox.warning(_live(self._parent), tr("update_check_failed_title"),
                                tr("update_gate_check_failed_msg",
                                   reason=_check_failure_reason(exc)))
        finally:
            _PROMPTING.pop()

    def deliver(self, found) -> None:
        """The check's answer: UpdateInfo, None, or the exception. Runs on
        the UI thread, inside a slot: nothing may escape."""
        if not self._close():
            return
        try:
            result = self._decide(found)
        except Exception:  # noqa: BLE001 - a failure here must not lock the user out
            vlog().exception("update at sign-in failed")
            result = PROCEED
        self._on_done(result)

    def _decide(self, found) -> str:
        parent = _live(self._parent)
        if isinstance(found, Exception):
            self._tell_check_failed(found)
            return PROCEED
        if found is None:
            return PROCEED
        if _session_in_progress():
            # Never quit under a labeling window: offered when it closes.
            _PENDING[:] = [(found, self._home)]
            return PROCEED
        _PROMPTING.append(True)
        try:
            if not _ask_required(parent, found):
                vlog().info("update %s required at sign-in: cancelled", found.version)
                # Handed over before and still not installed: this PC cannot
                # (a blocked installer reports nothing back). Do not lock
                # its user out.
                return (PROCEED if state.load(self._home).handed_over == found.version
                        else STAY)
            del _CANCELLED[:]
            under_way = (_install_zip(parent, found) if found.kind == "app"
                         else _install_full(parent, found))
        finally:
            _PROMPTING.pop()
        if under_way:
            state.mark_handed_over(found.version, self._home)
            return QUIT
        if "download" in _CANCELLED:
            return STAY                 # the user's own "cancel", a step later
        if "password" in _CANCELLED:
            # Linux: someone without the administrator password can never
            # install. Staying on the sign-in page would lock them out of
            # this PC for good.
            QMessageBox.warning(parent, tr("update_title"), tr("update_gate_no_password_msg"))
        # Anything else has been explained by its own message.
        vlog().info("update %s not installed at sign-in: continuing on %s",
                    found.version, read_build_info().version)
        return PROCEED


def require_update_at_sign_in(parent, on_done, *, home: Path | None = None):
    """Look for a newer version before the jobs page opens; `on_done` gets
    PROCEED, STAY or QUIT (see _SignInGate), at once or within
    SIGN_IN_CHECK_MS. Returns the gate to abandon() if the sign-in page
    closes first, or None when the answer was immediate.

    Never asks from a dev build, never on top of a prompt that is already
    open, and never while a labeling window is."""
    if (not read_build_info().is_release_build or _PROMPTING
            or _session_in_progress()):
        on_done(PROCEED)
        return None
    gate = _SignInGate(parent, on_done, home)
    gate.start()
    # A check (or a zip download) already running answers the gate; only
    # otherwise is a new one started -- never two at once.
    if not _RUNNING_CHECKS:
        check_for_updates(parent, home=home)
    return gate


def _periodic_check() -> None:
    if _PROMPTING:
        return  # a prompt is open; its own result is still being handled
    check_for_updates(None)


def start_periodic_checks(interval_ms: int = 4 * 3600 * 1000) -> None:
    """Check again every `interval_ms` while the app runs (once per app)."""
    if _PERIODIC:
        return
    timer = QTimer()
    timer.setInterval(interval_ms)
    timer.timeout.connect(_periodic_check)
    timer.start()
    _PERIODIC.append(timer)
