"""The check at sign-in: a newer version has to be installed before the jobs
page opens. Nothing here may lock a user out: a check or an install that
fails lets them in on the version they have."""
import threading

import pytest
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox

from labeling_tool.core import i18n
from labeling_tool.update import checker, installer, mac, state, ui
from labeling_tool.update.version import BuildInfo

_app = QApplication.instance() or QApplication([])


def _asset(name, size=5 * 1024 * 1024):
    return checker.Asset(name=name, url=f"https://x/{name}", size=size, sha256="a" * 64)


ZIP = checker.UpdateInfo(version="1.0.1", variant="full", kind="app", notes="- fixes",
                         assets=(_asset("update-v1.0.1-r1-windows.zip"),))
SETUP = checker.UpdateInfo(version="1.0.1", variant="full", kind="full", notes="- fixes",
                           assets=(_asset("LM_LabelingTool-Setup-v1.0.1.exe", 1500 << 20),))
DEB = checker.UpdateInfo(version="1.0.1", variant="full", kind="full", notes="- fixes",
                         assets=(_asset("lm-labeling-tool_1.0.1_amd64.deb", 1500 << 20),))
DMG = checker.UpdateInfo(version="1.0.1", variant="full", kind="full", notes="- fixes",
                         assets=(_asset("LM_LabelingTool-v1.0.1-macos14-arm64.dmg", 600 << 20),))


@pytest.fixture(autouse=True)
def seen(monkeypatch, tmp_path):
    """A released Windows build with nothing of the machine reachable: every
    message box, the required-update question, the installer, the relaunch
    and the quit are recorded. `seen["answer"]` is what the user clicks."""
    seen = {"boxes": [], "asked": [], "answer": True, "quit": [], "launched": [],
            "downloads": [], "popen": []}
    monkeypatch.setattr(checker, "current_platform", lambda: checker.WINDOWS)
    monkeypatch.setattr(ui.app_paths, "user_cache_home", lambda: tmp_path / "cache")
    monkeypatch.setattr(ui.app_paths, "app_home", lambda: tmp_path / "install")
    monkeypatch.setattr(ui, "read_build_info", lambda: BuildInfo("1.0.0", "full", None, "r1"))
    monkeypatch.setattr(ui, "_ask", lambda *a, **k: pytest.fail("the optional prompt"))
    monkeypatch.setattr(ui, "_ask_required",
                        lambda parent, info: seen["asked"].append(info) or seen["answer"])

    def download(url, dest, sha256, progress=None, **kw):
        seen["downloads"].append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"package")

    monkeypatch.setattr(ui.net_download, "download_file", download)
    monkeypatch.setattr(ui, "_is_cached", lambda info: False)
    monkeypatch.setattr(ui.installer, "launch_installer",
                        lambda path, log, **kw: seen["launched"].append(path.name))
    monkeypatch.setattr(ui.subprocess, "Popen", lambda cmd, **kw: seen["popen"].append(cmd))
    monkeypatch.setattr(QApplication, "quit", lambda: seen["quit"].append(True))
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(ui.QMessageBox, kind, staticmethod(
            lambda parent, title, text, *a, _kind=kind, **k:
            seen["boxes"].append((_kind, text))))
    ui._GATE.clear()
    ui._PENDING.clear()
    yield seen
    for gate in list(ui._GATE):
        gate.abandon()
    for _ in range(3):
        ui.wait_for_checks(5000)
        _app.processEvents()
    ui._PENDING.clear()


def _finds(monkeypatch, result):
    """What the look at GitHub answers: an UpdateInfo, None, or an exception."""
    def find(*a, **k):
        if isinstance(result, BaseException):
            raise result
        return result
    monkeypatch.setattr(ui.checker, "find_update", find)


def _settle():
    for _ in range(3):
        ui.wait_for_checks(5000)
        _app.processEvents()


def _gate(tmp_path):
    results = []
    gate = ui.require_update_at_sign_in(None, results.append, home=tmp_path)
    return gate, results


# ---------------------------------------------------------------- the check

def test_a_dev_build_is_let_in_at_once_without_asking_anybody(monkeypatch, tmp_path):
    monkeypatch.setattr(ui, "read_build_info", lambda: BuildInfo("0.0.0-dev", None, None))
    monkeypatch.setattr(ui.checker, "find_update", lambda *a, **k: pytest.fail("network"))
    gate, results = _gate(tmp_path)
    assert gate is None and results == [ui.PROCEED]


def test_the_check_runs_off_the_ui_thread(monkeypatch, tmp_path):
    threads = []
    monkeypatch.setattr(ui.checker, "find_update",
                        lambda *a, **k: threads.append(threading.current_thread()))
    gate, results = _gate(tmp_path)
    assert results == []                  # the caller's window keeps running
    _settle()
    assert threads and threads[0] is not threading.main_thread()
    assert results == [ui.PROCEED]


def test_up_to_date_goes_on_without_a_word(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, None)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.PROCEED] and seen["boxes"] == [] and seen["asked"] == []


@pytest.mark.parametrize("error,reason", [
    (TimeoutError("timed out"), "update_reason_network"),
    (OSError("no route"), "update_reason_network"),
    (ValueError("bad json"), "update_reason_other"),
])
def test_a_failed_check_says_why_and_lets_the_user_in(monkeypatch, tmp_path, seen,
                                                      error, reason):
    _finds(monkeypatch, error)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.PROCEED]
    [(kind, text)] = seen["boxes"]
    assert kind == "warning" and i18n.tr(reason) in text
    assert type(error).__name__ not in text          # plain words, not the raw error


def test_the_wait_is_capped_at_ten_seconds(monkeypatch, tmp_path, seen):
    """A check that hangs must not hold the sign-in: after the cap the user
    is let in, and the late answer is no longer the sign-in's business."""
    release = threading.Event()
    monkeypatch.setattr(ui.checker, "find_update",
                        lambda *a, **k: release.wait(10) and None)
    gate, results = _gate(tmp_path)
    assert ui.SIGN_IN_CHECK_MS == 10_000
    assert gate._timer.isActive() and gate._timer.isSingleShot()
    assert gate._timer.interval() == ui.SIGN_IN_CHECK_MS
    gate._timer.timeout.emit()                       # the cap, without the wait
    assert results == [ui.PROCEED]
    assert [kind for kind, _ in seen["boxes"]] == ["warning"]
    assert not gate._timer.isActive() and ui._GATE == []
    release.set()
    _settle()
    assert results == [ui.PROCEED]                   # the late answer adds nothing


def test_a_sign_in_page_that_closed_is_never_called_back(monkeypatch, tmp_path, seen):
    release = threading.Event()
    monkeypatch.setattr(ui.checker, "find_update",
                        lambda *a, **k: release.wait(10) and None)
    gate, results = _gate(tmp_path)
    gate.abandon()
    release.set()
    _settle()
    assert results == [] and seen["boxes"] == [] and ui._GATE == []


# ------------------------------------------------------------ a newer version

def test_cancel_stays_on_the_sign_in_page_and_installs_nothing(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, SETUP)
    seen["answer"] = False
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.STAY]
    assert seen["asked"] == [SETUP] and seen["downloads"] == [] and seen["quit"] == []
    assert state.load(tmp_path).skipped_version is None       # cancel is not "skip"


def test_a_skipped_version_is_required_all_the_same(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, SETUP)
    state.skip_version(SETUP.version, tmp_path)
    _, results = _gate(tmp_path)
    _settle()
    assert seen["asked"] == [SETUP] and results == [ui.QUIT]


def test_the_question_has_two_buttons_only(monkeypatch):
    """No "later", no "skip this version": update or stay signed out."""
    monkeypatch.undo()
    captured = {}

    def fake_exec(box):
        captured["buttons"] = [b.text() for b in box.buttons()]
        captured["text"] = box.text() + box.informativeText()
        captured["format"] = box.textFormat()
        box.close()
        return 0

    monkeypatch.setattr(checker, "current_platform", lambda: checker.WINDOWS)
    monkeypatch.setattr(QMessageBox, "exec_", fake_exec)
    assert ui._ask_required(None, SETUP) is False             # closed = cancel
    assert captured["buttons"] == [i18n.tr("update_btn_required"), i18n.tr("update_cancel")]
    assert "1.0.1" in captured["text"] and "fixes" in captured["text"]
    from PyQt5.QtCore import Qt
    assert captured["format"] == Qt.PlainText               # notes are remote text


def test_the_setup_exe_is_downloaded_handed_over_and_the_app_quits(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, SETUP)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.QUIT]
    assert seen["downloads"] == [SETUP.assets[0].url]
    assert seen["launched"] == [SETUP.assets[0].name]


def test_the_small_zip_is_applied_and_the_app_restarts(monkeypatch, tmp_path, seen):
    """Windows: asked first, then downloaded in front of the user -- not in
    the background as the optional prompt does."""
    _finds(monkeypatch, ZIP)
    applied = []
    monkeypatch.setattr(ui.patch, "apply_patch", lambda z, home, sha: applied.append(z.name))
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.QUIT]
    assert seen["asked"] == [ZIP] and applied == [ZIP.assets[0].name]
    assert seen["popen"] and seen["quit"] == [True]


def test_linux_applies_the_zip_with_the_password_prompt(monkeypatch, tmp_path, seen):
    monkeypatch.setattr(checker, "current_platform", lambda: checker.LINUX)
    _finds(monkeypatch, ZIP)
    ran = []
    monkeypatch.setattr(ui.installer, "apply_zip_linux",
                        lambda exe, z, sha: ran.append(z.name) or (installer.InstallOutcome.OK, ""))
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.QUIT] and ran == [ZIP.assets[0].name] and seen["popen"]


def test_a_dismissed_password_prompt_does_not_lock_the_user_out(monkeypatch, tmp_path, seen):
    """A user without the administrator password can never install: told so
    and let in, or this PC could not be used again."""
    monkeypatch.setattr(checker, "current_platform", lambda: checker.LINUX)
    _finds(monkeypatch, ZIP)
    monkeypatch.setattr(ui.installer, "apply_zip_linux",
                        lambda exe, z, sha: (installer.InstallOutcome.CANCELLED, ""))
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.PROCEED]
    assert [text for _, text in seen["boxes"]] == [i18n.tr("update_gate_no_password_msg")]
    assert seen["quit"] == []


def test_the_deb_is_installed_and_the_app_closes_to_be_restarted(monkeypatch, tmp_path, seen):
    monkeypatch.setattr(checker, "current_platform", lambda: checker.LINUX)
    _finds(monkeypatch, DEB)
    monkeypatch.setattr(ui.installer, "install_debs",
                        lambda paths, **kw: (installer.InstallOutcome.OK, ""))
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.QUIT]
    assert ("information", i18n.tr("update_linux_restart_msg")) in seen["boxes"]


def test_the_dmg_replaces_the_app_and_relaunches(monkeypatch, tmp_path, seen):
    bundle = tmp_path / "Applications" / mac.APP_NAME
    bundle.mkdir(parents=True)
    installs, relaunched = [], []
    monkeypatch.setattr(checker, "current_platform", lambda: checker.MAC_ARM)
    monkeypatch.setattr(ui.app_paths, "mac_bundle", lambda: bundle)
    monkeypatch.setattr(ui.mac, "preflight", lambda b: None)
    monkeypatch.setattr(ui.mac, "install_dmg",
                        lambda dmg, b, version, work_dir=None: installs.append(version))
    monkeypatch.setattr(ui.mac, "relaunch", lambda b: relaunched.append(b) or True)
    _finds(monkeypatch, DMG)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.QUIT] and installs == ["1.0.1"] and relaunched == [bundle]


def test_a_mac_that_cannot_replace_itself_is_told_and_let_in(monkeypatch, tmp_path, seen):
    monkeypatch.setattr(checker, "current_platform", lambda: checker.MAC_ARM)
    monkeypatch.setattr(ui.app_paths, "mac_bundle", lambda: tmp_path / "x.app")
    monkeypatch.setattr(ui.mac, "preflight", lambda b: mac.TRANSLOCATED)
    _finds(monkeypatch, DMG)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.PROCEED] and seen["downloads"] == []
    assert [kind for kind, _ in seen["boxes"]] == ["warning"]


def test_a_failed_download_is_explained_and_the_user_is_let_in(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, SETUP)

    def boom(*a, **k):
        raise ValueError("checksum mismatch")
    monkeypatch.setattr(ui.net_download, "download_file", boom)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.PROCEED]
    [(kind, text)] = seen["boxes"]
    assert kind == "critical" and "checksum" in text
    assert seen["launched"] == [] and seen["quit"] == []


def test_a_failed_install_is_explained_and_the_user_is_let_in(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, ZIP)

    def boom(*a, **k):
        raise ui.patch.PatchError("file in use")
    monkeypatch.setattr(ui.patch, "apply_patch", boom)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.PROCEED]
    assert any("file in use" in text for _, text in seen["boxes"])
    assert seen["quit"] == []


def test_cancelling_the_download_is_the_same_as_cancel(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, SETUP)

    def cancelled(*a, **k):
        raise ui.net_download.DownloadCancelled()
    monkeypatch.setattr(ui.net_download, "download_file", cancelled)
    _, results = _gate(tmp_path)
    _settle()
    assert results == [ui.STAY] and seen["boxes"] == []


# --------------------------------------------- beside the other update prompts

def test_a_check_already_running_answers_the_sign_in_instead_of_prompting(
        monkeypatch, tmp_path, seen):
    """The start-up check is still out when the user signs in: no second
    check, and its answer becomes the required question, not the optional
    prompt on top of it."""
    release = threading.Event()
    calls = []

    def find(*a, **k):
        calls.append(1)
        release.wait(10)
        return SETUP
    monkeypatch.setattr(ui.checker, "find_update", find)
    assert ui.check_for_updates(None, home=tmp_path) is not None     # start-up
    gate, results = _gate(tmp_path)
    release.set()
    _settle()
    assert calls == [1]
    assert seen["asked"] == [SETUP] and results == [ui.QUIT]


def test_a_zip_being_fetched_in_the_background_answers_the_sign_in(
        monkeypatch, tmp_path, seen):
    release = threading.Event()
    _finds(monkeypatch, ZIP)

    def slow_download(url, dest, sha256, progress=None, **kw):
        release.wait(10)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"zip")
    monkeypatch.setattr(ui.net_download, "download_file", slow_download)
    monkeypatch.setattr(ui.patch, "apply_patch", lambda *a: None)
    ui.check_for_updates(None, home=tmp_path)
    for _ in range(200):                             # until the download runs
        _app.processEvents()
        if any(isinstance(t, ui.UpdateDownloadThread) for t in ui._RUNNING_CHECKS):
            break
        threading.Event().wait(0.01)
    gate, results = _gate(tmp_path)
    release.set()
    _settle()
    assert seen["asked"] == [ZIP] and results == [ui.QUIT]


def test_no_periodic_check_starts_while_the_question_is_open(monkeypatch, tmp_path, seen):
    _finds(monkeypatch, SETUP)
    during = []
    monkeypatch.setattr(ui, "_ask_required",
                        lambda parent, info: during.append(list(ui._PROMPTING)) or False)
    _gate(tmp_path)
    _settle()
    assert during == [[True]] and ui._PROMPTING == []


def test_an_open_labeling_window_is_never_quit_over(monkeypatch, tmp_path, seen):
    """Cannot happen from the sign-in page as the app is built; if it ever
    does, the update waits for the window to close like any other."""
    win = QMainWindow()
    win.show()
    try:
        _finds(monkeypatch, SETUP)
        _, results = _gate(tmp_path)
        _settle()
        assert results == [ui.PROCEED]
        assert seen["asked"] == [] and seen["quit"] == [] and seen["downloads"] == []
    finally:
        win.close()


def test_a_prompt_already_on_screen_is_not_stacked_on(monkeypatch, tmp_path, seen):
    monkeypatch.setattr(ui.checker, "find_update", lambda *a, **k: pytest.fail("checked"))
    ui._PROMPTING.append(True)
    try:
        gate, results = _gate(tmp_path)
    finally:
        ui._PROMPTING.pop()
    assert gate is None and results == [ui.PROCEED]


def test_the_optional_checks_still_offer_later(monkeypatch, tmp_path, seen):
    """Start-up and the 4-hourly check are unchanged: three buttons."""
    _finds(monkeypatch, SETUP)
    asked = []
    monkeypatch.setattr(ui, "_ask", lambda parent, info: asked.append(info) or ui.LATER)
    ui.check_for_updates(None, home=tmp_path)
    _settle()
    assert asked == [SETUP] and seen["asked"] == []


# ---------------------------------------------------- findings of the review

def test_a_late_answer_puts_no_prompt_on_the_timeout_box(seen, monkeypatch, tmp_path):
    """`_ask` (the optional prompt) fails the test in the fixture above."""
    gate = ui._SignInGate(None, lambda result: seen.setdefault("done", []).append(result), tmp_path)
    gate.start()

    def box(*a, **k):                       # the answer comes while it is open
        ui._offer(None, SETUP, tmp_path)
        seen["boxes"].append(("warning", "timeout"))

    monkeypatch.setattr(ui.QMessageBox, "warning", staticmethod(box))
    gate._on_timeout()
    assert seen["done"] == [ui.PROCEED] and len(seen["boxes"]) == 1


def test_nothing_is_offered_before_the_sign_in(seen, tmp_path):
    from labeling_tool.ui.login_dialog import LoginDialog
    dlg = LoginDialog()
    dlg.show()
    try:
        ui._offer(None, SETUP, tmp_path)    # would be required a moment later
        assert not seen["asked"] and not seen["quit"]
    finally:
        dlg.close()


def test_a_pc_whose_installer_never_finishes_is_not_locked_out(seen, tmp_path):
    """The Setup exe reports nothing back. Still on the old version at the
    next sign-in, "cancel" lets the user in instead of asking for ever."""
    def answer(update):
        seen["answer"] = update
        gate = ui._SignInGate(None, lambda r: None, tmp_path)
        return gate._decide(SETUP)

    assert answer(False) == ui.STAY         # never tried: required
    assert answer(True) == ui.QUIT          # handed over to Setup
    assert answer(False) == ui.PROCEED      # it did not take
    newer = checker.UpdateInfo(version="1.0.2", variant="full", kind="full", notes="",
                               assets=SETUP.assets)
    seen["answer"] = False
    assert ui._SignInGate(None, lambda r: None, tmp_path)._decide(newer) == ui.STAY
