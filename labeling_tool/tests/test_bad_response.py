"""A 200 answer of the wrong shape, or a local disk error, ends the fetch with
a message: an exception escaping a Qt slot would abort the whole app."""
import json

import pytest
import responses
from PyQt5.QtWidgets import QApplication

from labeling_tool.api.client import ViewerApiClient
from labeling_tool.api.error_text import error_key
from labeling_tool.api.errors import ViewerApiError
from labeling_tool.session import workspace as ws_mod
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.ui import fetch_dialog as fd

_app = QApplication.instance() or QApplication([])
BASE = "https://a"
URL = f"{BASE}/api/viewer/sessions/7/photos/"


def _photo(**kw):
    return {"timestamp": 1, "photoId": 1, "reportPhotoNum": 1, "pxPerCm": 2.0,
            "stitchedUrl": "u", "maskUrl": "m", **kw}


BAD = {
    "a list": [],
    "null": None,
    "no photos": {"total": 1},
    "photos not a list": {"total": 1, "photos": {"1": {}}},
    "photo not an object": {"total": 1, "photos": [5]},
    "no timestamp": {"total": 1, "photos": [{"photoId": 1}]},
    "null timestamp": {"total": 1, "photos": [_photo(timestamp=None)]},
    "text timestamp": {"total": 1, "photos": [_photo(timestamp="today")]},
    "text number": {"total": 1, "photos": [_photo(reportPhotoNum="x")]},
    "text scale": {"total": 1, "photos": [_photo(pxPerCm="x")]},
}


@pytest.fixture
def dlg(monkeypatch, tmp_path):
    monkeypatch.setattr(ws_mod, "DEFAULT_DATA_ROOT", tmp_path)
    monkeypatch.setattr(fd, "save_config", lambda *a: None)
    monkeypatch.setattr(fd, "attach_session_log", lambda *a: None)
    monkeypatch.setattr(fd, "download_photos", lambda *a, **k: [])
    d = fd.FetchDialog(base=BASE, key="k")
    d._selected_sid = lambda: 7
    d.shown = []
    monkeypatch.setattr(fd.QMessageBox, "critical",
                        lambda _p, title, msg: d.shown.append(msg))
    # "no photos in this range" is a modal box too
    monkeypatch.setattr(fd.QMessageBox, "warning", lambda *a, **k: None)
    yield d
    d.close()


@pytest.mark.parametrize("body", BAD.values(), ids=BAD.keys())
@responses.activate
def test_a_wrong_shape_is_a_typed_server_error(body):
    responses.add(responses.GET, URL, body=json.dumps(body), status=200)
    with pytest.raises(ViewerApiError) as ei:
        ViewerApiClient(BASE, "k").list_photos(7)
    assert ei.value.code == "BAD_RESPONSE"
    assert error_key(ei.value) == "err_server"


@responses.activate
def test_an_html_page_is_a_server_error_not_a_network_error():
    responses.add(responses.GET, URL, body="<html>login</html>", status=200)
    with pytest.raises(ViewerApiError) as ei:
        ViewerApiClient(BASE, "k").list_photos(7)
    assert error_key(ei.value) == "err_server"


@responses.activate
def test_an_error_body_that_is_not_an_object_still_gives_the_status():
    responses.add(responses.GET, URL, body='["down"]', status=502)
    with pytest.raises(ViewerApiError) as ei:
        ViewerApiClient(BASE, "k").list_photos(7)
    assert ei.value.http_status == 502


@responses.activate
def test_the_fetch_screen_reports_it_and_stays_open(dlg):
    responses.add(responses.GET, URL, body='{"total": 1}', status=200)
    dlg._on_fetch()
    assert dlg.shown == [fd.tr("err_server")]
    assert dlg.result() != dlg.Accepted


@responses.activate
def test_null_numbers_do_not_stop_the_fetch(dlg):
    responses.add(responses.GET, URL, status=200, body=json.dumps(
        {"total": 1, "photos": [_photo(photoId=None, reportPhotoNum=None, pxPerCm=None)]}))
    dlg.rb_range.setChecked(True)
    dlg.sp_from.setValue(1)
    dlg._on_fetch()                              # number 0: outside the range
    dlg.rb_all.setChecked(True)
    dlg._on_fetch()
    assert dlg.shown == [] and dlg.result() == dlg.Accepted


@pytest.mark.parametrize("target", ["ensure", "save"])
@responses.activate
def test_a_disk_error_is_reported(dlg, monkeypatch, target):
    responses.add(responses.GET, URL, status=200,
                  body=json.dumps({"total": 1, "photos": [_photo()]}))

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(*((ws_mod.Workspace, "ensure") if target == "ensure"
                          else (Manifest, "save")), full)
    dlg._on_fetch()
    assert dlg.shown == [fd.tr("err_disk")]
    assert dlg.result() != dlg.Accepted
    assert not dlg.progress.isVisibleTo(dlg) and dlg.lbl_status.text() == ""


def test_a_failed_manifest_save_keeps_the_old_one(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    m = Manifest(session_id=7, base=BASE)
    m.save(path)
    before = path.read_text(encoding="utf-8")
    m.add(PhotoEntry(filename="1.jpg", timestamp=1, photo_id=1,
                     report_photo_num=1, px_per_cm=1.0))
    from labeling_tool.session import manifest as mod

    def fail(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(mod.os, "replace", fail)
    with pytest.raises(OSError):
        m.save(path)
    assert path.read_text(encoding="utf-8") == before
    assert [p.name for p in tmp_path.iterdir()] == ["manifest.json"]


@responses.activate
def test_an_empty_text_number_reads_as_missing(dlg):
    responses.add(responses.GET, URL, status=200, body=json.dumps(
        {"total": 1, "photos": [_photo(pxPerCm="")]}))
    dlg._on_fetch()
    assert dlg.shown == [] and dlg.result() == dlg.Accepted


@pytest.mark.parametrize("count", ["many", [1], {}, True, None, -1, 3_000_000_000])
def test_a_job_list_with_a_bad_photo_count_still_lists_the_job(dlg, count):
    dlg.client.list_sessions = lambda: [{"sessionId": 7, "photoCount": count}]
    dlg._load_sessions()                       # runs from showEvent: must not raise
    assert dlg.cb_session.itemData(0) == 7
    assert dlg._session_counts == {}
