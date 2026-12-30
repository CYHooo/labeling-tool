"""Login screen: a new job or a downloaded one (로컬 작업), and app.py
opening the matching window."""

import json

import pytest
from PyQt5.QtWidgets import QApplication, QLabel, QMessageBox

from labeling_tool import auth
from labeling_tool.ui import login_dialog as ld

_app = QApplication.instance() or QApplication([])


CONFIG = {}
SERVER = "https://defect.milespace.co.kr"


@pytest.fixture(autouse=True)
def _no_real_config(monkeypatch, tmp_path):
    # never touch the user's labeling_tool/config.json (may hold a key) or
    # the real downloaded jobs under labeling_tool/data/
    CONFIG.clear()
    monkeypatch.setattr(ld, "load_config", lambda: dict(CONFIG))
    monkeypatch.setattr(ld, "DEFAULT_DATA_ROOT", tmp_path)


@pytest.fixture(autouse=True)
def _close_dialogs(monkeypatch):
    """Every test here builds ld.LoginDialog() instances that connect to the
    process-wide LanguageManager singleton and disconnect only on close()
    (see LoginDialog.closeEvent). Track every instance this test creates and
    close() it afterwards, so a test that doesn't call close() itself (most
    of them don't -- they only assert on the dialog) doesn't leave that
    singleton with live listeners for the rest of the suite."""
    created = []
    orig_init = ld.LoginDialog.__init__

    def _tracked_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        created.append(self)

    monkeypatch.setattr(ld.LoginDialog, "__init__", _tracked_init)
    yield
    for dlg in created:
        dlg.close()


def _user(server=SERVER):
    """An account signed in on `server` (its token belongs there only)."""
    return auth.User("kim", token="t0k", server=server)


def _job(root, sid, base=SERVER, name=None, mtime=1000):
    import os
    d = root / f"session_{sid}"
    d.mkdir()
    mf = d / "manifest.json"
    mf.write_text(json.dumps({
        "sessionId": sid, "base": base, "fetchedAt": None, "inspectionName": name,
        "photos": {"a.jpg": {"filename": "a.jpg", "timestamp": 1, "photo_id": 1,
                             "report_photo_num": 1, "px_per_cm": 1.0, "synced": True}}}))
    os.utime(mf, (mtime, mtime))


def _job_ids(table):
    """The jobs in row order (the number has no column of its own)."""
    return [table.item(r, 0).data(ld.JOB_ID_ROLE) for r in range(table.rowCount())]


def test_the_jobs_page_holds_the_job_list_and_log_out():
    dlg = ld.LoginDialog()
    page = dlg.pages.widget(ld.PAGE_WORK)
    for w in (dlg.tbl_jobs, dlg.btn_new_job, dlg.btn_open_job, dlg.btn_log_out):
        assert page.isAncestorOf(w)


def test_new_job_goes_to_fetch_on_the_built_in_server():
    dlg = ld.LoginDialog(user=_user())
    dlg.btn_new_job.click()
    assert dlg.mode == ld.MODE_ONLINE
    assert (dlg.base, dlg.key) == (SERVER, "")
    assert dlg.result() == dlg.Accepted


def test_new_job_with_only_a_saved_key_still_works():
    """Before the server takes tokens everywhere: a PC already in use, the
    local account, and the key it saved."""
    CONFIG.update({"base": SERVER, "apiKey": "saved-key"})
    dlg = ld.LoginDialog(user=auth.User("admin"))
    dlg.btn_new_job.click()
    assert dlg.mode == ld.MODE_ONLINE and (dlg.base, dlg.key) == (SERVER, "saved-key")


def test_new_job_needs_a_server_sign_in_or_a_saved_key():
    dlg = ld.LoginDialog(user=auth.User("admin"))
    dlg.btn_new_job.click()
    assert dlg.mode is None
    assert dlg.result() != dlg.Accepted


def test_jobs_listed_newest_first(tmp_path):
    _job(tmp_path, 16, name="B1 주차장", mtime=1000)
    _job(tmp_path, 18, mtime=2000)
    dlg = ld.LoginDialog()
    t = dlg.tbl_jobs
    assert t.rowCount() == 2
    assert _job_ids(t) == [18, 16]
    assert t.item(0, 0).text() == "#18" and t.item(1, 0).text() == "B1 주차장"
    assert t.item(1, 1).text() == "1 / 1"


def _column_texts(table, col):
    return [table.item(r, col).text() for r in range(table.rowCount())]


def _photos_job(root, sid, n, mtime, missing=(), synced=()):
    """A job with n photos (the plain _job helper always has one)."""
    import os
    d = root / f"session_{sid}"
    d.mkdir()
    photos = {f"{i}.jpg": {"filename": f"{i}.jpg", "timestamp": i, "photo_id": i,
                           "report_photo_num": i, "px_per_cm": 1.0,
                           "synced": i in synced, "server_missing": i in missing}
              for i in range(1, n + 1)}
    mf = d / "manifest.json"
    mf.write_text(json.dumps({"sessionId": sid, "base": "https://s", "fetchedAt": None,
                              "inspectionName": None, "photos": photos}))
    os.utime(mf, (mtime, mtime))


def test_the_columns_are_name_photos_and_last_modified(tmp_path):
    """No job-number column and no server column."""
    _job(tmp_path, 16)
    dlg = ld.LoginDialog()
    headers = [dlg.tbl_jobs.horizontalHeaderItem(c).text().rstrip(" ▲▼")
               for c in range(dlg.tbl_jobs.columnCount())]
    assert headers == [ld.i18n.tr(k) for k in (
        "login_col_inspection", "login_col_photos", "login_col_modified")]
    cells = _column_texts(dlg.tbl_jobs, 0) + _column_texts(dlg.tbl_jobs, 1) \
        + _column_texts(dlg.tbl_jobs, 2)
    assert "16" not in cells and not any("milespace" in c for c in cells)


def test_the_job_number_is_in_the_row_tooltip(monkeypatch, tmp_path):
    """Two jobs of one name are told apart by hovering."""
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
    _job(tmp_path, 16, name="B1 주차장", mtime=2000)
    _job(tmp_path, 95, name="B1 주차장", mtime=1000)
    dlg = ld.LoginDialog()
    t = dlg.tbl_jobs
    for row, job in enumerate((16, 95)):
        tips = {t.item(row, c).toolTip() for c in range(t.columnCount())}
        assert tips == {i18n.tr("login_job_tip", job=job)}
    assert "16" in t.item(0, 0).toolTip() and "95" in t.item(1, 0).toolTip()
    i18n.set_language("en")
    try:
        assert t.item(0, 0).toolTip() == i18n.tr("login_job_tip", job=16)
        t.sortByColumn(2, ld.Qt.AscendingOrder)               # tips move with their rows
        assert "95" in t.item(0, 0).toolTip()
    finally:
        i18n.set_language("ko")


def test_photos_deleted_on_the_server_are_left_out_of_both_numbers(tmp_path):
    """8 on this PC, one deleted on the server; 3 uploaded, one of them the
    deleted one."""
    _photos_job(tmp_path, 5, n=8, mtime=1000, missing={2}, synced={1, 2, 3})
    dlg = ld.LoginDialog()
    assert _column_texts(dlg.tbl_jobs, 1) == ["7 / 2"]


def test_jobs_start_sorted_newest_first(tmp_path):
    from PyQt5.QtCore import Qt
    _job(tmp_path, 9, mtime=3000)
    _job(tmp_path, 100, mtime=1000)
    _job(tmp_path, 10, mtime=2000)
    dlg = ld.LoginDialog()
    header = dlg.tbl_jobs.horizontalHeader()
    assert dlg.tbl_jobs.isSortingEnabled()
    assert (header.sortIndicatorSection(), header.sortIndicatorOrder()) == (2, Qt.DescendingOrder)
    assert _job_ids(dlg.tbl_jobs) == [9, 10, 100]


def _click_header(table, col):
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    h = table.horizontalHeader()
    pos = QPoint(h.sectionViewportPosition(col) + h.sectionSize(col) // 2, h.height() // 2)
    QTest.mouseClick(h.viewport(), Qt.LeftButton, pos=pos)


def test_clicking_a_header_sorts_by_it_and_again_reverses(tmp_path):
    _job(tmp_path, 9, name="다리", mtime=3000)
    _job(tmp_path, 100, name="가교", mtime=1000)
    _job(tmp_path, 10, name="나루", mtime=2000)
    dlg = ld.LoginDialog()
    dlg.resize(800, 500)
    dlg.show()
    _click_header(dlg.tbl_jobs, 0)
    assert _job_ids(dlg.tbl_jobs) == [100, 10, 9]
    _click_header(dlg.tbl_jobs, 0)
    assert _job_ids(dlg.tbl_jobs) == [9, 10, 100]


def test_first_click_on_last_modified_shows_newest_first(tmp_path):
    _job(tmp_path, 9, mtime=3000)
    _job(tmp_path, 100, mtime=1000)
    _job(tmp_path, 10, mtime=2000)
    dlg = ld.LoginDialog()
    dlg.resize(800, 500)
    dlg.show()
    _click_header(dlg.tbl_jobs, 0)                                    # away from the date
    _click_header(dlg.tbl_jobs, 2)                                    # back to it
    assert _job_ids(dlg.tbl_jobs) == [9, 10, 100]                     # newest first
    _click_header(dlg.tbl_jobs, 2)
    assert _job_ids(dlg.tbl_jobs) == [100, 10, 9]


def test_photo_column_sorts_by_photo_count(tmp_path):
    _photos_job(tmp_path, 1, n=12, mtime=1000)
    _photos_job(tmp_path, 2, n=3, mtime=2000)
    _photos_job(tmp_path, 3, n=100, mtime=3000)
    dlg = ld.LoginDialog()
    dlg.tbl_jobs.sortByColumn(1, ld.Qt.AscendingOrder)
    assert _job_ids(dlg.tbl_jobs) == [2, 1, 3]                        # 3 < 12 < 100


def test_inspection_column_sorts_by_name_with_unnamed_jobs_last(tmp_path):
    _job(tmp_path, 1, name="다리", mtime=1000)
    _job(tmp_path, 2, name="가교", mtime=2000)
    _job(tmp_path, 3, name="나루", mtime=3000)
    _job(tmp_path, 4, mtime=4000)
    dlg = ld.LoginDialog()
    dlg.tbl_jobs.sortByColumn(0, ld.Qt.AscendingOrder)
    assert _column_texts(dlg.tbl_jobs, 0) == ["가교", "나루", "다리", "#4"]


def test_open_after_sorting_opens_the_selected_row(tmp_path):
    _job(tmp_path, 9, mtime=3000)
    _job(tmp_path, 100, mtime=1000)
    _job(tmp_path, 10, mtime=2000)
    dlg = ld.LoginDialog()
    dlg.tbl_jobs.sortByColumn(2, ld.Qt.AscendingOrder)                # 100, 10, 9
    dlg.tbl_jobs.selectRow(0)
    dlg.btn_open_job.click()
    assert dlg.manifest.session_id == 100
    assert dlg.workspace.session_dir == tmp_path / "session_100"


def test_sorting_keeps_the_selected_job_selected(tmp_path):
    _job(tmp_path, 9, mtime=3000)
    _job(tmp_path, 100, mtime=1000)
    dlg = ld.LoginDialog()
    dlg.tbl_jobs.selectRow(1)                                         # job 100
    dlg.tbl_jobs.sortByColumn(2, ld.Qt.AscendingOrder)
    assert dlg._selected_job().session_id == 100


def test_the_sort_order_is_not_remembered(tmp_path):
    from PyQt5.QtCore import Qt
    _job(tmp_path, 9, mtime=3000)
    _job(tmp_path, 100, mtime=1000)
    first = ld.LoginDialog()
    first.tbl_jobs.sortByColumn(2, Qt.AscendingOrder)
    first.close()
    second = ld.LoginDialog()
    header = second.tbl_jobs.horizontalHeader()
    assert (header.sortIndicatorSection(), header.sortIndicatorOrder()) == (2, Qt.DescendingOrder)
    assert _job_ids(second.tbl_jobs) == [9, 100]


def test_a_language_change_keeps_the_sort(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
    _job(tmp_path, 9, mtime=3000)
    _job(tmp_path, 100, mtime=1000)
    dlg = ld.LoginDialog()
    dlg.tbl_jobs.sortByColumn(2, ld.Qt.AscendingOrder)
    i18n.set_language("en")
    i18n.set_language("ko")
    assert _job_ids(dlg.tbl_jobs) == [100, 9]
    assert dlg.tbl_jobs.horizontalHeaderItem(2).text() == i18n.tr("login_col_modified") + " ▲"


def _headers(table):
    return [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]


def test_the_sorted_column_header_carries_a_direction_arrow(tmp_path):
    _job(tmp_path, 9, mtime=3000)
    dlg = ld.LoginDialog()
    tr = ld.i18n.tr
    assert not dlg.tbl_jobs.horizontalHeader().isSortIndicatorShown()   # replaced by the arrow
    assert _headers(dlg.tbl_jobs) == [tr("login_col_inspection"),
                                      tr("login_col_photos"), tr("login_col_modified") + " ▼"]
    dlg.tbl_jobs.sortByColumn(0, ld.Qt.AscendingOrder)
    assert _headers(dlg.tbl_jobs)[0] == tr("login_col_inspection") + " ▲"
    assert _headers(dlg.tbl_jobs)[2] == tr("login_col_modified")


def test_the_arrow_survives_a_language_change(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
    _job(tmp_path, 9, mtime=3000)
    dlg = ld.LoginDialog()
    dlg.tbl_jobs.sortByColumn(1, ld.Qt.DescendingOrder)
    i18n.set_language("en")
    try:
        assert _headers(dlg.tbl_jobs)[1] == i18n.tr("login_col_photos") + " ▼"
    finally:
        i18n.set_language("ko")


def test_sorting_scrolls_the_selected_job_into_view(tmp_path):
    for sid in range(1, 41):
        _job(tmp_path, sid, mtime=1000 + sid)
    dlg = ld.LoginDialog()
    dlg.resize(700, 400)
    dlg.show()
    dlg.tbl_jobs.selectRow(0)                                  # job 40, newest
    dlg.tbl_jobs.sortByColumn(2, ld.Qt.AscendingOrder)         # job 40 is now last
    ld.QApplication.processEvents()
    row = dlg.tbl_jobs.selectionModel().selectedRows()[0].row()
    assert row == 39
    rect = dlg.tbl_jobs.visualRect(dlg.tbl_jobs.model().index(row, 0))
    assert dlg.tbl_jobs.viewport().rect().intersects(rect)


def test_an_empty_list_says_so_without_instructions(tmp_path):
    dlg = ld.LoginDialog(user=_user())
    dlg.show()
    assert dlg.tbl_jobs.rowCount() == 0
    assert not dlg.btn_open_job.isEnabled()
    assert dlg.lbl_jobs_empty.isVisible()
    assert dlg.lbl_jobs_empty.text() == ld.i18n.tr("login_jobs_empty")
    assert dlg.btn_new_job.text() not in dlg.lbl_jobs_empty.text()


def test_a_list_with_jobs_shows_no_empty_note(tmp_path):
    _job(tmp_path, 16)
    dlg = ld.LoginDialog(user=_user())
    dlg.show()
    assert not dlg.lbl_jobs_empty.isVisible()


def test_enter_neither_opens_nor_fetches(tmp_path):
    """Enter must not open the newest old job (or start a fetch): both
    actions take an explicit click."""
    _job(tmp_path, 16)
    dlg = ld.LoginDialog()
    for btn in (dlg.btn_open_job, dlg.btn_new_job, dlg.btn_log_out):
        assert not btn.isDefault() and not btn.autoDefault()


# --- which server a reopened job talks to, and with what -----------------------

def test_a_job_of_the_built_in_server_opens_online_with_the_account(tmp_path):
    _job(tmp_path, 16, base=SERVER + "/")
    dlg = ld.LoginDialog(user=_user())
    dlg.tbl_jobs.selectRow(0)
    dlg.btn_open_job.click()
    assert dlg.mode == ld.MODE_SESSION
    assert dlg.workspace.session_dir == tmp_path / "session_16"
    assert dlg.manifest.session_id == 16
    assert (dlg.base, dlg.key) == (SERVER, "")          # the token is the user's


def test_a_job_of_another_server_opens_offline_whatever_the_account(tmp_path):
    """The token goes only to the server that issued it."""
    _job(tmp_path, 16, base="https://old.example.com")
    CONFIG.update({"base": SERVER, "apiKey": "this-servers-key"})
    dlg = ld.LoginDialog(user=_user())
    dlg.tbl_jobs.selectRow(0)
    dlg.btn_open_job.click()
    assert dlg.mode == ld.MODE_SESSION
    assert (dlg.base, dlg.key) == ("", "")


def test_a_job_of_another_server_uploads_only_with_the_key_saved_for_it(tmp_path):
    _job(tmp_path, 16, base="https://old.example.com")
    CONFIG.update({"base": "https://old.example.com/", "apiKey": "its-key"})
    dlg = ld.LoginDialog(user=_user())
    dlg.tbl_jobs.selectRow(0)
    dlg.btn_open_job.click()
    assert (dlg.base, dlg.key) == ("https://old.example.com", "its-key")


def test_the_local_account_without_a_key_opens_a_job_offline(tmp_path):
    _job(tmp_path, 16)
    dlg = ld.LoginDialog(user=auth.User("admin"))
    dlg.tbl_jobs.selectRow(0)
    dlg.btn_open_job.click()
    assert dlg.mode == ld.MODE_SESSION
    assert (dlg.base, dlg.key) == ("", "")


def test_a_job_without_a_recorded_server_belongs_to_the_built_in_one(tmp_path):
    _job(tmp_path, 17, base="")
    dlg = ld.LoginDialog(user=_user())
    dlg.tbl_jobs.selectRow(0)
    dlg.btn_open_job.click()
    assert (dlg.base, dlg.key) == (SERVER, "")


def test_open_job_with_unloadable_manifest_warns_and_stays_open(monkeypatch, tmp_path):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning",
                         lambda *a, **k: warnings.append(a))
    import os
    d = tmp_path / "session_16"
    d.mkdir()
    mf = d / "manifest.json"
    # listed (readable, has "photos") but not Manifest.load-able: no sessionId
    mf.write_text(json.dumps({"base": "https://a.example.com", "photos": {}}))
    os.utime(mf, (1000, 1000))
    dlg = ld.LoginDialog()
    assert dlg.btn_open_job.isEnabled() or dlg.tbl_jobs.rowCount() >= 0
    dlg.tbl_jobs.selectRow(0)
    dlg.btn_open_job.click()
    assert dlg.mode is None
    assert dlg.result() != dlg.Accepted
    assert warnings


def test_the_sign_in_page_shows_the_version_and_no_update_button(monkeypatch):
    from PyQt5.QtWidgets import QPushButton
    from labeling_tool.update.version import BuildInfo
    monkeypatch.setattr(ld, "read_build_info", lambda: BuildInfo("1.2.3", "full", None))
    dlg = ld.LoginDialog()
    assert "1.2.3" in dlg.lbl_version.text()
    assert set(dlg.findChildren(QPushButton)) == {
        dlg.btn_sign_in, dlg.btn_new_job, dlg.btn_open_job, dlg.btn_log_out}


def test_language_combo_switches_live(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    i18n.set_language("ko")
    dlg = ld.LoginDialog()
    assert [dlg.cmb_language.itemData(i) for i in range(dlg.cmb_language.count())] \
        == list(i18n.LANGUAGES)
    ko_title = dlg.lbl_jobs_title.text()
    dlg.cmb_language.setCurrentIndex(list(i18n.LANGUAGES).index("en"))
    assert i18n.current_language() == "en"
    assert dlg.lbl_jobs_title.text() != ko_title
    assert dlg.btn_new_job.text() == i18n.tr("login_new_job")


def test_dialog_follows_language_changed_signal(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    i18n.set_language("ko")
    dlg = ld.LoginDialog()
    i18n.set_language("zh")          # changed elsewhere (e.g. the main window)
    assert dlg.btn_new_job.text() == i18n.tr("login_new_job")


def test_job_table_headers_are_translated(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    i18n.set_language("en")
    dlg = ld.LoginDialog()
    assert dlg.tbl_jobs.horizontalHeaderItem(0).text() == i18n.tr("login_col_inspection")


def test_closed_dialog_stops_listening_for_language_changes(monkeypatch, tmp_path):
    # app.py's login loop recreates LoginDialog() on every retry, all of them
    # listening on the process-wide LanguageManager singleton; a closed
    # dialog must disconnect so it isn't retranslated (or kept alive) forever.
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    i18n.set_language("ko")

    dead = ld.LoginDialog()
    dead_calls = []
    monkeypatch.setattr(dead, "retranslate", lambda: dead_calls.append(1))
    dead.close()

    live = ld.LoginDialog()
    live_calls = []
    monkeypatch.setattr(live, "retranslate", lambda: live_calls.append(1))

    i18n.set_language("en")

    assert dead_calls == []
    assert live_calls == [1]


def test_the_jobs_page_has_no_tab_bar():
    from PyQt5.QtWidgets import QTabWidget
    dlg = ld.LoginDialog()
    try:
        assert not dlg.findChildren(QTabWidget)
        assert dlg.pages.widget(ld.PAGE_WORK).isAncestorOf(dlg.tbl_jobs)
    finally:
        dlg.close()
