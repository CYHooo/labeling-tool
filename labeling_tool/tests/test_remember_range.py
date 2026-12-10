"""A range fetch (범위 지정) is remembered in the job's manifest, so opening
the job again later -- from the local job list or the fetch screen's
"open" -- shows that range again instead of every photo from number 1.

Regression: a job fetched as 278~639 reopened on photo 1 of all 1002, and
the user could not find the photos they had labeled."""

import json

from PyQt5.QtWidgets import QApplication, QMessageBox

from labeling_tool.core import i18n
from labeling_tool.session import naming
from labeling_tool.session.focus import focus_from_manifest
from labeling_tool.session.manifest import Manifest, PhotoEntry

_app = QApplication.instance() or QApplication([])


def _manifest(nums, base="https://x", focus=None, legacy=False):
    """legacy=True: as loaded from a manifest written before ranges were kept."""
    mf = Manifest(session_id=95, base=base)
    for n in nums:
        mf.add(PhotoEntry(filename=naming.stitched_filename(1000 + n), timestamp=1000 + n,
                          photo_id=n, report_photo_num=n, px_per_cm=1.0))
    if focus is not None:
        mf.focus_from, mf.focus_to = focus
    mf.focus_recorded = not legacy
    return mf


def _save_legacy(mf, path):
    """Write `mf` the way a pre-range version did: no focusRange key."""
    mf.save(path)
    data = json.loads(path.read_text())
    data.pop("focusRange")
    path.write_text(json.dumps(data))


def _names(nums):
    return [naming.stitched_filename(1000 + n) for n in nums]


# ---- manifest + rebuilding the focus ----------------------------------------

def test_manifest_keeps_the_fetched_range(tmp_path):
    path = tmp_path / "manifest.json"
    _manifest([1, 2, 3], focus=(2, 0)).save(path)
    back = Manifest.load(path)
    assert (back.focus_from, back.focus_to) == (2, 0)


def test_a_manifest_written_before_the_range_was_kept_loads_without_one(tmp_path):
    path = tmp_path / "manifest.json"
    _save_legacy(_manifest([1, 2]), path)              # an older manifest
    back = Manifest.load(path)
    assert back.focus_from is None and focus_from_manifest(back) is None
    assert back.focus_recorded is False                # the log may fill it in once
    back.save(path)
    assert Manifest.load(path).focus_recorded is True  # ...and only once


def test_focus_from_manifest_lists_the_range_in_photo_order():
    f = focus_from_manifest(_manifest([9, 3, 5, 7, 1], focus=(3, 7)))
    assert (f.from_num, f.to_num) == (3, 7)
    assert list(f.filenames) == _names([3, 5, 7])


def test_focus_to_zero_runs_to_the_last_photo():
    f = focus_from_manifest(_manifest([1, 2, 3, 4], focus=(3, 0)))
    assert list(f.filenames) == _names([3, 4])


def test_no_range_or_an_empty_one_gives_no_focus():
    assert focus_from_manifest(_manifest([1, 2])) is None
    assert focus_from_manifest(_manifest([1, 2], focus=(50, 60))) is None


# ---- jobs fetched before the range was kept: read it from the job log ---------

_LOG = """15:04:17.745 INFO  === session 95 fetch start (base=https://x fromNum=0 toNum=0) ===
15:10:21.006 INFO  download done: 1002 ok, 0 failed
17:38:24.095 INFO  === session 95 fetch start (base=https://x fromNum=278 toNum=639) ===
17:39:52.731 INFO  download done: 362 ok, 0 failed
"""


def test_an_old_job_takes_the_range_of_its_last_fetch_from_the_log(tmp_path):
    from labeling_tool.session.focus import restore_range_from_log
    (tmp_path / "vapi.log").write_text(_LOG, encoding="utf-8")
    mf = _manifest([1, 278, 300, 639, 700], legacy=True)
    assert restore_range_from_log(mf, tmp_path) is True
    assert (mf.focus_from, mf.focus_to) == (278, 639)
    assert list(focus_from_manifest(mf).filenames) == _names([278, 300, 639])


def test_the_log_never_overrides_a_kept_range_or_a_whole_job_fetch(tmp_path):
    from labeling_tool.session.focus import restore_range_from_log
    (tmp_path / "vapi.log").write_text(_LOG, encoding="utf-8")
    kept = _manifest([1, 2], focus=(1, 1), legacy=True)
    assert restore_range_from_log(kept, tmp_path) is False
    assert (kept.focus_from, kept.focus_to) == (1, 1)
    whole = (_LOG + "18:00:00.000 INFO  === session 95 fetch start (base=https://x fromNum=0 toNum=0) ===\n"
             "18:05:00.000 INFO  download done: 1002 ok, 0 failed\n")
    (tmp_path / "vapi.log").write_text(whole, encoding="utf-8")
    mf = _manifest([1, 2], legacy=True)
    assert restore_range_from_log(mf, tmp_path) is False and mf.focus_from is None


def test_a_range_fetch_that_never_finished_is_not_taken(tmp_path):
    """Review finding: "fetch start" is logged before the download, so a
    fetch that failed (network, empty range) leaves a range that never
    applied; the last COMPLETED fetch counts."""
    from labeling_tool.session.focus import restore_range_from_log
    failed = _LOG + "19:00:00.000 INFO  === session 95 fetch start (base=https://x fromNum=1 toNum=100) ===\n"
    (tmp_path / "vapi.log").write_text(failed, encoding="utf-8")
    mf = _manifest([1, 278, 300], legacy=True)
    assert restore_range_from_log(mf, tmp_path) is True
    assert (mf.focus_from, mf.focus_to) == (278, 639)


def test_a_manifest_saved_by_this_version_never_reads_the_log(tmp_path):
    """A whole-job manifest written now has focusRange: null -- the log must
    not turn it into a range (only manifests from before ranges were kept)."""
    from labeling_tool.session.focus import restore_range_from_log
    path = tmp_path / "manifest.json"
    _manifest([1, 278, 300]).save(path)
    assert json.loads(path.read_text())["focusRange"] is None
    (tmp_path / "vapi.log").write_text(_LOG, encoding="utf-8")
    mf = Manifest.load(path)
    assert restore_range_from_log(mf, tmp_path) is False and mf.focus_from is None


def test_no_log_or_an_unreadable_one_changes_nothing(tmp_path):
    from labeling_tool.session.focus import restore_range_from_log
    mf = _manifest([1, 2], legacy=True)
    assert restore_range_from_log(mf, tmp_path) is False            # no vapi.log
    (tmp_path / "vapi.log").write_bytes(b"\xff\xfe garbage")
    assert restore_range_from_log(mf, tmp_path) is False


def test_opening_an_old_local_job_restores_and_saves_the_logged_range(monkeypatch, tmp_path):
    from labeling_tool.ui import login_dialog as ld
    monkeypatch.setattr(ld, "load_config", lambda: {"apiKey": "k"})
    monkeypatch.setattr(ld, "save_config", lambda base, key: None)
    monkeypatch.setattr(ld, "DEFAULT_DATA_ROOT", tmp_path)
    monkeypatch.setattr(ld, "attach_session_log", lambda *a: None)
    job = tmp_path / "session_95"
    job.mkdir()
    _save_legacy(_manifest([1, 2, 278, 279, 640]), job / "manifest.json")
    (job / "vapi.log").write_text(_LOG, encoding="utf-8")
    dlg = ld.LoginDialog()
    try:
        dlg.tbl_jobs.selectRow(0)
        dlg.btn_open_job.click()
        assert list(dlg.focus.filenames) == _names([278, 279])
        saved = Manifest.load(job / "manifest.json")
        assert (saved.focus_from, saved.focus_to) == (278, 639)
    finally:
        dlg.close()


# ---- fetch screen ------------------------------------------------------------

def _fetch_dialog(monkeypatch, tmp_path, nums=range(1, 11)):
    from labeling_tool.session import workspace as ws_mod
    from labeling_tool.ui import fetch_dialog as fd
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    monkeypatch.setattr(ws_mod, "DEFAULT_DATA_ROOT", tmp_path / "data")
    monkeypatch.setattr(fd, "save_config", lambda *a: None)
    monkeypatch.setattr(fd, "attach_session_log", lambda *a: None)
    photos = [{"timestamp": 1000 + n, "photoId": n, "reportPhotoNum": n, "pxPerCm": 1.0}
              for n in nums]
    monkeypatch.setattr(fd.FetchDialog, "_fetch_all_photos",
                        staticmethod(lambda c, sid: photos))
    monkeypatch.setattr(fd, "download_photos", lambda *a, **k: [])
    i18n.set_language("ko")
    d = fd.FetchDialog(base="https://x", key="k")
    d.client.list_sessions = lambda: [{"sessionId": 95, "inspectionName": "t",
                                       "photoCount": len(photos)}]
    d._load_sessions()
    d.cb_session.setEditText("95")
    return d


def _saved(tmp_path):
    return Manifest.load(tmp_path / "data" / "session_95" / "manifest.json")


def test_a_range_fetch_writes_the_range_into_the_manifest(monkeypatch, tmp_path):
    d = _fetch_dialog(monkeypatch, tmp_path)
    try:
        d.rb_range.setChecked(True)
        d.sp_from.setValue(5)
        d.sp_to.setValue(7)
        d._on_fetch()
        saved = _saved(tmp_path)
        assert (saved.focus_from, saved.focus_to) == (5, 7)
    finally:
        d.close()


def test_fetching_every_photo_forgets_an_old_range(monkeypatch, tmp_path):
    _manifest(range(1, 11), focus=(5, 7)).save(
        tmp_path / "data" / "session_95" / "manifest.json")
    d = _fetch_dialog(monkeypatch, tmp_path)
    monkeypatch.setattr(d, "_ask_existing", lambda sid: "refetch")
    try:
        d._on_fetch()                                  # 사진 전체
        assert _saved(tmp_path).focus_from is None and d.focus is None
    finally:
        d.close()


def test_open_with_a_range_applies_it_and_remembers_it(monkeypatch, tmp_path):
    """The way to set the range on a job fetched before ranges were kept:
    no download, the job opens on 278~639 and stays that way."""
    _manifest(range(1, 11)).save(tmp_path / "data" / "session_95" / "manifest.json")
    d = _fetch_dialog(monkeypatch, tmp_path)
    monkeypatch.setattr(d, "_ask_existing", lambda sid: "open")
    try:
        d.rb_range.setChecked(True)
        d.sp_from.setValue(4)
        d.sp_to.setValue(6)
        d._on_fetch()
        assert list(d.focus.filenames) == _names([4, 5, 6])
        saved = _saved(tmp_path)
        assert (saved.focus_from, saved.focus_to) == (4, 6)
    finally:
        d.close()


def test_open_with_every_photo_keeps_the_remembered_range(monkeypatch, tmp_path):
    _manifest(range(1, 11), focus=(8, 0)).save(
        tmp_path / "data" / "session_95" / "manifest.json")
    d = _fetch_dialog(monkeypatch, tmp_path)
    monkeypatch.setattr(d, "_ask_existing", lambda sid: "open")
    try:
        d._on_fetch()                                  # default 사진 전체 + 열기
        assert list(d.focus.filenames) == _names([8, 9, 10])
    finally:
        d.close()


# ---- local job list ------------------------------------------------------------

def test_opening_a_local_job_restores_its_range(monkeypatch, tmp_path):
    from labeling_tool.ui import login_dialog as ld
    monkeypatch.setattr(ld, "load_config", lambda: {"apiKey": "k"})
    monkeypatch.setattr(ld, "save_config", lambda base, key: None)
    monkeypatch.setattr(ld, "DEFAULT_DATA_ROOT", tmp_path)
    monkeypatch.setattr(ld, "attach_session_log", lambda *a: None)
    _manifest(range(1, 11), focus=(4, 6)).save(tmp_path / "session_95" / "manifest.json")
    dlg = ld.LoginDialog()
    try:
        dlg.tbl_jobs.selectRow(0)
        dlg.btn_open_job.click()
        assert dlg.mode == ld.MODE_SESSION
        assert list(dlg.focus.filenames) == _names([4, 5, 6])
    finally:
        dlg.close()


def test_a_local_job_opens_the_window_with_the_login_focus(monkeypatch):
    from labeling_tool import app as app_module
    from labeling_tool import auth
    from labeling_tool.session.focus import PhotoFocus
    from labeling_tool.ui import login_dialog as ld
    from labeling_tool.update import ui as update_ui
    from labeling_tool.tests.test_app_main import _FakeApp, _FakeSignal
    focus = PhotoFocus(4, 6, ("a.jpg",))
    made = []

    class _Login:
        def __init__(self, *a, user=None, **k):
            self.fewshotRequested = _FakeSignal()
            self.user = auth.User("admin")
            self.mode, self.base, self.key = ld.MODE_SESSION, "", ""
            self.workspace = type("W", (), {"session_id": 95})()
            self.manifest = type("M", (), {"photos": {}})()
            self.focus = focus

        def exec_(self):
            return 1

    class _Window:
        def __init__(self, workspace, manifest, client, focus=None, user=None):
            made.append(focus)

        def show(self):
            pass

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _Login)
    monkeypatch.setattr(app_module, "ViewerMainWindow", _Window)
    monkeypatch.setattr(_FakeApp, "exec_", lambda self: 0, raising=False)
    monkeypatch.setattr(update_ui, "prompt_pending_update", lambda: None)
    app_module.main([])
    assert made == [focus]


# ---- the range is kept as photos, not numbers ----------------------------------
# The server renumbers a job's photos after a deletion, so "278~639" names other
# photos a week later (job 95: 347 photos deleted on the server, the rest shifted
# by up to a few hundred). The range keeps the photos it was fetched with.

def test_the_range_photos_survive_a_renumbering():
    from labeling_tool.session.focus import set_focus_range
    mf = _manifest([1, 2, 3, 4, 5])
    set_focus_range(mf, 3, 4)
    # photos 1 and 2 were deleted on the server: 3..5 became 1..3
    for n, new in ((3, 1), (4, 2), (5, 3)):
        mf.get(naming.stitched_filename(1000 + n)).report_photo_num = new
    f = focus_from_manifest(mf)
    assert list(f.filenames) == _names([3, 4])
    assert (f.from_num, f.to_num) == (3, 4)        # the label: the range as fetched


def test_the_range_photos_are_saved_and_loaded(tmp_path):
    from labeling_tool.session.focus import set_focus_range
    path = tmp_path / "manifest.json"
    mf = _manifest([1, 2, 3])
    set_focus_range(mf, 2, 0)
    mf.save(path)
    back = Manifest.load(path)
    assert back.focus_timestamps == [1002, 1003]
    assert list(focus_from_manifest(back).filenames) == _names([2, 3])


def test_a_range_saved_without_photos_still_works_by_number(tmp_path):
    path = tmp_path / "manifest.json"
    _manifest([1, 2, 3], focus=(2, 3)).save(path)      # 0.2.22: numbers only
    data = json.loads(path.read_text())
    data["focusRange"].pop("timestamps", None)
    path.write_text(json.dumps(data))
    back = Manifest.load(path)
    assert back.focus_timestamps is None
    assert list(focus_from_manifest(back).filenames) == _names([2, 3])


def test_a_range_whose_photos_are_all_gone_gives_no_focus():
    from labeling_tool.session.focus import set_focus_range
    mf = _manifest([1, 2, 3])
    set_focus_range(mf, 2, 3)
    mf.remove(naming.stitched_filename(1002))
    mf.remove(naming.stitched_filename(1003))
    assert focus_from_manifest(mf) is None


def test_the_log_range_is_kept_as_photos(tmp_path):
    from labeling_tool.session.focus import restore_range_from_log
    (tmp_path / "vapi.log").write_text(_LOG, encoding="utf-8")
    mf = _manifest(range(270, 650), legacy=True)
    assert restore_range_from_log(mf, tmp_path) is True
    assert len(mf.focus_timestamps) == 639 - 278 + 1


def test_a_range_fetch_keeps_the_fetched_photos(monkeypatch, tmp_path):
    d = _fetch_dialog(monkeypatch, tmp_path)
    try:
        d.rb_range.setChecked(True)
        d.sp_from.setValue(5)
        d.sp_to.setValue(7)
        d._on_fetch()
        assert sorted(_saved(tmp_path).focus_timestamps) == [1005, 1006, 1007]
    finally:
        d.close()


def test_a_range_refetch_renumbers_the_kept_photos_outside_it(monkeypatch, tmp_path):
    # on this PC: photos 1..10. On the server photo 2 was deleted, so 3..10
    # are now 2..9. Refetching 5~6 must not leave 7..10 on their old numbers.
    _manifest(range(1, 11)).save(tmp_path / "data" / "session_95" / "manifest.json")
    d = _fetch_dialog(monkeypatch, tmp_path, nums=())
    server = [{"timestamp": 1000 + n, "photoId": n,
               "reportPhotoNum": n if n < 2 else n - 1, "pxPerCm": 1.0}
              for n in range(1, 11) if n != 2]
    from labeling_tool.api.photos import PhotoList
    from labeling_tool.ui import fetch_dialog as fd
    whole = PhotoList(server)
    whole.complete = True
    monkeypatch.setattr(fd.FetchDialog, "_fetch_all_photos",
                        staticmethod(lambda c, sid: whole))
    monkeypatch.setattr(d, "_ask_existing", lambda sid: "refetch")
    try:
        d.rb_range.setChecked(True)
        d.sp_from.setValue(5)
        d.sp_to.setValue(6)
        d._on_fetch()
        saved = _saved(tmp_path)
        nums = {e.timestamp - 1000: e.report_photo_num for e in saved.photos.values()}
        assert nums[10] == 9 and nums[3] == 2
        assert saved.get(naming.stitched_filename(1002)).server_missing is True
    finally:
        d.close()


def test_a_numbers_only_range_is_pinned_to_its_photos_before_a_refresh():
    from labeling_tool.session.focus import pin_focus_photos
    mf = _manifest([1, 2, 3, 4], focus=(2, 3))
    assert mf.focus_timestamps is None
    assert pin_focus_photos(mf) is True
    assert mf.focus_timestamps == [1002, 1003]
    assert pin_focus_photos(mf) is False               # once
    assert pin_focus_photos(_manifest([1, 2])) is False  # whole job


def test_opening_a_local_job_pins_a_numbers_only_range(monkeypatch, tmp_path):
    from labeling_tool.ui import login_dialog as ld
    monkeypatch.setattr(ld, "load_config", lambda: {"apiKey": "k"})
    monkeypatch.setattr(ld, "save_config", lambda base, key: None)
    monkeypatch.setattr(ld, "DEFAULT_DATA_ROOT", tmp_path)
    monkeypatch.setattr(ld, "attach_session_log", lambda *a: None)
    path = tmp_path / "session_95" / "manifest.json"
    _manifest(range(1, 11), focus=(4, 6)).save(path)       # as 0.2.22 wrote it
    assert "timestamps" not in json.loads(path.read_text())["focusRange"]
    dlg = ld.LoginDialog()
    try:
        dlg.tbl_jobs.selectRow(0)
        dlg.btn_open_job.click()
        assert Manifest.load(path).focus_timestamps == [1004, 1005, 1006]
    finally:
        dlg.close()


def test_a_range_never_pins_a_photo_gone_from_the_server():
    from labeling_tool.session.focus import set_focus_range
    mf = _manifest([1, 2, 3])
    mf.get(naming.stitched_filename(1002)).server_missing = True   # stale "2"
    set_focus_range(mf, 2, 3)
    assert mf.focus_timestamps == [1003]


def test_a_range_matching_nothing_stays_kept_by_number():
    from labeling_tool.session.focus import pin_focus_photos, set_focus_range
    mf = _manifest([1, 2])
    set_focus_range(mf, 50, 60)
    assert mf.focus_timestamps is None
    assert pin_focus_photos(mf) is False
