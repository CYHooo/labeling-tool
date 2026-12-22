"""macOS update, front end: preflight before the download, the install off
the UI thread, messages, quitting -- and the startup clean-up in app.main."""
import time
import threading

import pytest
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox

from labeling_tool import app as app_module
from labeling_tool.core import i18n
from labeling_tool.update import checker, mac, ui
from labeling_tool.update.version import BuildInfo

_app = QApplication.instance() or QApplication([])

INFO = checker.UpdateInfo(
    version="1.0.1", variant="full", kind="full", notes="- fixes",
    assets=(checker.Asset(name="LM_LabelingTool-v1.0.1-macos-arm64.dmg",
                          url="https://x/a.dmg", size=600 * 1024 * 1024, sha256="a" * 64),))


@pytest.fixture
def on_mac(monkeypatch, tmp_path):
    """An Apple Silicon Mac that agreed to the update: the install, the
    relaunch, the quit and every message box are recorded, not performed."""
    bundle = tmp_path / "Applications" / mac.APP_NAME
    bundle.mkdir(parents=True)
    cache = tmp_path / "cache"
    seen = {"bundle": bundle, "cache": cache, "downloads": [], "installs": [],
            "relaunch": [], "quit": [], "boxes": [], "relaunch_ok": True}

    def download(url, dest, sha256, progress=None, **kw):
        seen["downloads"].append((url, dest, sha256))
        dest.write_bytes(b"dmg")

    def install_dmg(dmg, bundle, version, work_dir=None):
        seen["installs"].append((dmg, bundle, version, work_dir))
        seen["thread"] = threading.current_thread()
        seen["dmg_present"] = dmg.is_file()

    def box(kind):
        return staticmethod(lambda parent, title, text, *a, **k:
                            seen["boxes"].append((kind, title, text)))

    monkeypatch.setattr(ui.checker, "current_platform", lambda: checker.MAC_ARM)
    monkeypatch.setattr(ui.app_paths, "user_cache_home", lambda: cache)
    monkeypatch.setattr(ui.app_paths, "mac_bundle", lambda: bundle)
    monkeypatch.setattr(ui, "_ask", lambda *a, **k: ui.UPDATE)
    monkeypatch.setattr(ui.net_download, "download_file", download)
    monkeypatch.setattr(ui.mac, "install_dmg", install_dmg)
    monkeypatch.setattr(ui.mac, "relaunch",
                        lambda b: seen["relaunch"].append(b) or seen["relaunch_ok"])
    monkeypatch.setattr(ui.installer, "launch_installer",
                        lambda *a, **k: pytest.fail("the Windows installer ran"))
    monkeypatch.setattr(ui.installer, "install_debs",
                        lambda *a, **k: pytest.fail("dpkg ran"))
    monkeypatch.setattr(QApplication, "quit", lambda: seen["quit"].append(True))
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(ui.QMessageBox, kind, box(kind))
    return seen


def _cache_files(seen):
    return [p for p in seen["cache"].rglob("*")] if seen["cache"].exists() else []


def test_the_dmg_is_downloaded_installed_and_the_new_app_started(on_mac):
    assert ui.prompt_and_install(None, INFO) is True
    (url, dest, sha), = on_mac["downloads"]
    assert (url, dest.name, sha) == ("https://x/a.dmg", INFO.assets[0].name, "a" * 64)
    assert on_mac["installs"] == [(dest, on_mac["bundle"], "1.0.1", dest.parent)]
    assert on_mac["dmg_present"] is True
    assert on_mac["relaunch"] == [on_mac["bundle"]]
    assert on_mac["boxes"] == []
    # Hundreds of MB that nothing would ever delete.
    assert _cache_files(on_mac) == []


def test_the_install_runs_off_the_ui_thread_behind_the_notice(on_mac, monkeypatch):
    from PyQt5.QtCore import QTimer
    looked = threading.Event()

    def slow_install(dmg, bundle, version, work_dir=None):
        on_mac["thread"] = threading.current_thread()
        looked.wait(5)

    def look():
        on_mac["labels"] = [w.labelText() for w in QApplication.topLevelWidgets()
                            if isinstance(w, ui._BusyNotice) and w.isVisible()]
        looked.set()

    monkeypatch.setattr(ui.mac, "install_dmg", slow_install)
    QTimer.singleShot(0, look)
    assert ui.prompt_and_install(None, INFO) is True
    assert on_mac["thread"] is not threading.main_thread()
    assert on_mac["labels"] == [i18n.tr("update_mac_installing")]


@pytest.mark.parametrize("reason, key", [
    (mac.TRANSLOCATED, "update_mac_blocked_translocated"),
    (mac.DISK_IMAGE, "update_mac_blocked_disk_image"),
    (mac.NOT_WRITABLE, "update_mac_blocked_not_writable"),
    (mac.NO_BUNDLE, "update_mac_blocked_other"),
])
def test_an_install_that_cannot_be_replaced_says_why_before_downloading(
        on_mac, monkeypatch, reason, key):
    monkeypatch.setattr(ui.mac, "preflight", lambda bundle: reason)
    assert ui.prompt_and_install(None, INFO) is False
    assert on_mac["downloads"] == [] and on_mac["installs"] == []
    (kind, title, text), = on_mac["boxes"]
    assert kind == "warning"
    assert text == i18n.tr(key, url=ui._releases_url())
    assert _cache_files(on_mac) == []


def test_preflight_looks_at_the_running_bundle(on_mac, monkeypatch):
    asked = []
    monkeypatch.setattr(ui.mac, "preflight", lambda bundle: asked.append(bundle))
    ui.prompt_and_install(None, INFO)
    assert asked == [on_mac["bundle"]]


def test_a_failed_install_is_reported_and_the_app_keeps_running(on_mac, monkeypatch):
    def broken(*a, **k):
        raise mac.MacUpdateError(mac.VERIFY, "codesign: a sealed resource is missing")

    monkeypatch.setattr(ui.mac, "install_dmg", broken)
    assert ui.prompt_and_install(None, INFO) is False
    (kind, title, text), = on_mac["boxes"]
    assert kind == "warning" and title == i18n.tr("update_failed_title")
    assert text == i18n.tr("update_mac_failed_msg", url=ui._releases_url(),
                           detail="codesign: a sealed resource is missing")
    assert on_mac["relaunch"] == [] and on_mac["quit"] == []
    assert _cache_files(on_mac) == []


def test_a_failed_roll_back_tells_the_user_where_the_app_is(on_mac, monkeypatch):
    backup = mac.backup_path(on_mac["bundle"])

    def stranded(*a, **k):
        raise mac.MacUpdateError(mac.ROLLBACK, "PermissionError", path=backup)

    monkeypatch.setattr(ui.mac, "install_dmg", stranded)
    assert ui.prompt_and_install(None, INFO) is False
    (kind, title, text), = on_mac["boxes"]
    assert kind == "critical"
    assert text == i18n.tr("update_mac_rollback_failed_msg", name=backup.name,
                           url=ui._releases_url())
    assert backup.name in text
    assert on_mac["relaunch"] == []


@pytest.mark.parametrize("where", ["preflight", "install_dmg", "relaunch", "mac_bundle"])
def test_no_exception_escapes_the_slot(on_mac, monkeypatch, where):
    # PyQt5 aborts the process on an exception raised inside a slot.
    def boom(*a, **k):
        raise RuntimeError("unexpected")

    owner = ui.app_paths if where == "mac_bundle" else ui.mac
    monkeypatch.setattr(owner, where, boom)
    result = ui.prompt_and_install(None, INFO)
    if where == "relaunch":
        # The new version is in place; only starting it failed.
        assert result is True
        assert on_mac["boxes"][0][2] == i18n.tr("update_mac_restart_msg")
    else:
        assert result is False
        assert on_mac["boxes"][0][0] == "critical"


def test_a_failed_download_installs_nothing(on_mac, monkeypatch):
    def offline(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(ui.net_download, "download_file", offline)
    assert ui.prompt_and_install(None, INFO) is False
    assert on_mac["installs"] == []
    assert on_mac["boxes"][0][0] == "critical"
    assert _cache_files(on_mac) == []


def test_a_cancelled_download_is_silent(on_mac, monkeypatch):
    def cancelled(url, dest, sha256, progress=None, **kw):
        dest.with_name(dest.name + ".part").write_bytes(b"half")
        raise ui.net_download.DownloadCancelled()

    monkeypatch.setattr(ui.net_download, "download_file", cancelled)
    assert ui.prompt_and_install(None, INFO) is False
    assert on_mac["installs"] == [] and on_mac["boxes"] == []
    assert _cache_files(on_mac) == []


def test_an_app_that_does_not_restart_asks_the_user_to_open_it(on_mac):
    on_mac["relaunch_ok"] = False
    assert ui.prompt_and_install(None, INFO) is True
    assert on_mac["boxes"] == [
        ("information", i18n.tr("update_title"), i18n.tr("update_mac_restart_msg"))]


def _run_check(monkeypatch, tmp_path):
    monkeypatch.setattr(ui, "read_build_info", lambda: BuildInfo("1.0.0", "full", None))
    monkeypatch.setattr(ui.checker, "find_update", lambda *a, **k: INFO)
    thread = ui.check_for_updates(None, home=tmp_path)
    thread.wait(5000)
    _app.processEvents()


def test_the_old_process_quits_once_the_new_app_is_in_place(on_mac, monkeypatch, tmp_path):
    _run_check(monkeypatch, tmp_path)
    assert len(on_mac["installs"]) == 1
    assert on_mac["quit"] == [True]


def test_a_failed_install_does_not_quit(on_mac, monkeypatch, tmp_path):
    def broken(*a, **k):
        raise mac.MacUpdateError(mac.COPY, "ditto: No space left on device")

    monkeypatch.setattr(ui.mac, "install_dmg", broken)
    _run_check(monkeypatch, tmp_path)
    assert on_mac["quit"] == []


def test_an_open_session_is_never_quit_under_the_user(on_mac, monkeypatch, tmp_path):
    # Quitting would skip the labeling window's closeEvent (unsaved work):
    # the update waits until that window is closed.
    ui._PENDING.clear()
    session = QMainWindow()
    session.show()
    try:
        _run_check(monkeypatch, tmp_path)
        assert on_mac["downloads"] == [] and on_mac["installs"] == []
        assert on_mac["quit"] == []
        assert [found for found, _home in ui._PENDING] == [INFO]
    finally:
        session.close()
        session.deleteLater()
    # app.main calls this after the session's event loop returned, then exits.
    assert ui.prompt_pending_update() is True
    assert len(on_mac["installs"]) == 1


# ------------------------------------------------------------ the prompt text

@pytest.mark.parametrize("lang", ["ko", "zh", "en"])
def test_the_prompt_does_not_blame_the_runtime_on_a_mac(on_mac, monkeypatch, tmp_path, lang):
    # Every macOS update is the whole dmg; "the runtime changed" is untrue.
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    i18n.set_language(lang)
    assert ui.prompt_text(INFO) == i18n.tr("update_available", version="1.0.1") \
        + i18n.tr("update_download_size", size=600)


@pytest.mark.parametrize("lang", ["ko", "zh", "en"])
def test_every_mac_text_exists_in_every_language(lang):
    from labeling_tool.core.i18n import strings_en
    table = __import__(f"labeling_tool.core.i18n.strings_{lang}", fromlist=["STRINGS"]).STRINGS
    keys = {k for k in strings_en.STRINGS if k.startswith("update_mac_")}
    assert len(keys) == 8
    assert keys <= set(table)


# --------------------------------------------------------- app.main at startup

@pytest.fixture
def frozen_mac(monkeypatch, tmp_path):
    from labeling_tool import selftest
    from labeling_tool.update import patch
    bundle = tmp_path / mac.APP_NAME
    order = []
    monkeypatch.setattr("labeling_tool.core.app_paths.is_frozen", lambda: True)
    monkeypatch.setattr("labeling_tool.core.app_paths.mac_bundle", lambda: bundle)
    monkeypatch.setattr(checker, "current_platform", lambda: checker.MAC_INTEL)
    # Nothing may write inside the signed bundle.
    monkeypatch.setattr(patch, "recover", lambda root: pytest.fail("patch.recover ran"))
    monkeypatch.setattr(patch, "cleanup", lambda root: pytest.fail("patch.cleanup ran"))
    monkeypatch.setattr(mac, "cleanup", lambda b: order.append(("cleanup", b)))
    monkeypatch.setattr(mac, "restore_displaced",
                        lambda b: order.append(("restore", b)) and None)
    monkeypatch.setattr(mac, "relaunch", lambda b: order.append(("relaunch", b)) or True)
    monkeypatch.setattr(selftest, "run_selftest", lambda v: order.append("selftest") or 0)
    return bundle, order


def test_a_selftest_removes_nothing(frozen_mac):
    bundle, order = frozen_mac
    assert app_module.main(["--selftest=full"]) == 0
    assert order == ["selftest"]


def test_the_previous_version_goes_only_once_a_window_has_been_up(frozen_mac, monkeypatch):
    """Until then it is the user's only working copy if the new one crashes
    while it builds its window."""
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    bundle, order = frozen_mac
    monkeypatch.setattr(app_module, "_CLEANUP_DELAY_MS", 0)
    app_module._clean_up_after_update_later(bundle)
    assert order == []                          # nothing without an event loop
    for _ in range(100):
        app.processEvents()
        if order:
            break
        time.sleep(0.01)
    assert order == [("cleanup", bundle)]


class _Stop(Exception):
    """Raised by the fake QApplication: main() got as far as the window."""


def _stop(*a, **k):
    raise _Stop()


def test_a_normal_mac_start_checks_for_a_displaced_app_first(frozen_mac, monkeypatch):
    bundle, order = frozen_mac
    monkeypatch.setattr(app_module, "QApplication", _stop)
    with pytest.raises(_Stop):
        app_module.main([])
    assert order == [("restore", bundle)]


def test_a_displaced_app_moves_back_and_starts_from_there(frozen_mac, monkeypatch):
    bundle, order = frozen_mac
    home = bundle.with_name("LM_LabelingTool.app")
    previous = mac.backup_path(home)
    monkeypatch.setattr("labeling_tool.core.app_paths.mac_bundle", lambda: previous)
    monkeypatch.setattr(mac, "restore_displaced",
                        lambda b: order.append(("restore", b)) or home)
    monkeypatch.setattr(app_module, "QApplication",
                        lambda *a: pytest.fail("a window opened from the stale path"))
    assert app_module.main([]) == 0
    assert order == [("restore", previous), ("relaunch", home)]


def test_a_mac_clean_up_that_fails_does_not_stop_startup(frozen_mac, monkeypatch):
    bundle, order = frozen_mac

    def boom(b):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(mac, "restore_displaced", boom)
    monkeypatch.setattr(app_module, "QApplication", _stop)
    with pytest.raises(_Stop):
        app_module.main([])
    assert app_module.main(["--selftest=full"]) == 0
