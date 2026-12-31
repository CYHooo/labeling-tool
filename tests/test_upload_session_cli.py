"""tools/upload_session_cli.py sends what the app sends for the classes
added on the server: registering replaces a photo's classAreas, so a CLI
upload that left them out would delete them on the server."""
import cv2
import pytest
import numpy as np

from labeling_tool.core.classes import parse_classes
from labeling_tool.session import mask_store
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from tools import upload_session_cli as cli

_LISTING = {"classes": [{"classId": 3, "name": "백태"}],
            "retired": [{"classId": 7, "name": "들뜸"}]}


def _job(tmp_path, label):
    ws = Workspace(root=tmp_path, session_id=45)
    ws.ensure()
    mf = Manifest(session_id=45, base="")
    fn = "stitched_1.jpg"
    mf.add(PhotoEntry(filename=fn, timestamp=1001, photo_id=1, report_photo_num=1,
                      px_per_cm=10.0))
    for folder in (ws.labeling_dir, ws.highlight_dir, ws.repair15_dir):
        folder.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(folder / mask_store.mask_name(fn)), label)
    return ws, mf


def test_the_cli_sends_class_areas_and_names_unknown_ids(tmp_path, capsys):
    label = np.zeros((20, 20), np.uint8)
    label[0:2, 0:2] = 3          # in use
    label[4:7, 4:7] = 7          # retired: still sent
    label[10, 10] = 9            # unknown to the server
    label[15, 0:5] = 1
    ws, mf = _job(tmp_path, label)
    items, cache, unknown = cli.build_items(ws, mf, 45, parse_classes(_LISTING))
    assert items[0]["classAreas"] == [
        {"classId": 3, "areaMm2": 4.0, "pixelCount": 4},
        {"classId": 7, "areaMm2": 9.0, "pixelCount": 9}]
    assert unknown == [9]
    sent = cv2.imdecode(np.frombuffer(cache[1001]["mask"], np.uint8), cv2.IMREAD_UNCHANGED)
    assert (sent == label).all(), "the mask file goes unchanged"
    assert items[0]["crackMetrics"]["defectType"] == 0
    assert "classAreas[#3=4px, #7=9px]" in capsys.readouterr().out


def test_the_cli_item_without_added_classes_is_as_before(tmp_path):
    label = np.zeros((20, 20), np.uint8)
    label[2:6, 2:6] = 2
    ws, mf = _job(tmp_path, label)
    items, _cache, unknown = cli.build_items(ws, mf, 45, parse_classes(_LISTING))
    assert "classAreas" not in items[0] and unknown == []
    assert items[0]["crackMetrics"]["spallingMm2"] == pytest.approx(16.0)


def test_the_cli_warns_about_unknown_ids_before_uploading(tmp_path, monkeypatch, capsys):
    label = np.zeros((20, 20), np.uint8)
    label[0:2, 0:2] = 3
    label[10, 10] = 9
    ws, mf = _job(tmp_path, label)
    mf.save(ws.manifest_path)
    sent = {}

    class _Client:
        base_url = "https://viewer.example.com"

        def __init__(self, **kw):
            pass

        def list_classes(self):
            return _LISTING

    def fake_upload(client, *, session_id, items, **kw):
        sent["items"] = items
        return {"uploaded": len(items), "failed": []}

    monkeypatch.setattr(cli.Workspace, "default", classmethod(lambda cls, sid: ws))
    monkeypatch.setattr(cli, "_sign_in", lambda base, key: "token")
    monkeypatch.setattr(cli, "load_config", lambda: {})
    monkeypatch.setattr(cli, "ViewerApiClient", _Client)
    monkeypatch.setattr(cli, "upload_session", fake_upload)
    monkeypatch.setattr(cli, "attach_session_log", lambda d: d / "upload.log")
    assert cli.main(45) == 0
    out = capsys.readouterr().out
    assert "WARNING: class ids unknown to the server (#9)" in out
    assert [a["classId"] for a in sent["items"][0]["classAreas"]] == [3]
