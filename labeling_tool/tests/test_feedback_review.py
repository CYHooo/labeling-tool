"""Findings of the review of the UI feedback branch, one test each."""
import http.server
import threading

import cv2
import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication, QMessageBox

import labeling_tool.ui.derived_mask_worker as dmw
from labeling_tool.api.errors import ViewerApiError
from labeling_tool.core import i18n
from labeling_tool.core.bbox import load_bboxes
from labeling_tool.core.classes import LabelClass
from labeling_tool.session import mask_store, naming
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])
A, B = (naming.stitched_filename(n) for n in (1, 2))


@pytest.fixture
def make(tmp_path):
    wins = []

    def _make(settle=True):
        ws = Workspace(root=tmp_path, session_id=45)
        ws.ensure()
        manifest = Manifest(session_id=45, base="")
        mask = np.zeros((400, 400), np.uint8)
        mask[40:60, 40:60] = 2
        for num, name in enumerate((A, B), start=1):
            cv2.imwrite(str(ws.origin_dir / name), np.zeros((400, 400, 3), np.uint8))
            cv2.imwrite(str(ws.detected_dir / naming.detected_mask_filename(num)), mask)
            manifest.add(PhotoEntry(filename=name, timestamp=num, photo_id=num,
                                    report_photo_num=num, px_per_cm=1.0))
        win = ViewerMainWindow(ws, manifest, None)
        wins.append(win)
        win.show()
        if settle:
            _settle()
        return win

    yield _make
    for win in wins:
        win.close()


def _settle():
    for _ in range(3):
        dmw.wait_for_derived()
        QApplication.processEvents()


def _draw(win, area=np.s_[300:320, 300:320]):
    win.canvas.layers[2][area] = 255
    win._on_mask_edited()


def _saved(win):
    return len(load_bboxes(win.output_dir / mask_store.bbox_name(A)))


# ---- labels
def _with_second_area(win):
    win._apply_class_registry(
        win.class_registry.with_class(LabelClass(3, "x", "area", "#00ff00")),
        win._class_sync_status)
    c = win.canvas
    c.set_class_visible(2, False)
    c.current_class_id = 3
    c.brush_size = 10
    c._ensure_layer(3)
    return c


def test_a_hidden_class_that_loses_pixels_is_shown(make):
    c = _with_second_area(make())
    c._brush_paint_at((50, 50), (52, 52))
    assert c.is_class_visible(2)


def test_a_hidden_class_that_is_not_touched_stays_hidden(make):
    c = _with_second_area(make())
    c._brush_paint_at((200, 200), (210, 200))
    assert not c.is_class_visible(2)


def test_filling_shows_the_borders(make):
    c = _with_second_area(make())
    c.fill_at(200, 200)
    assert c.is_class_visible(2)


def test_an_old_contour_does_not_take_the_new_masks_fit_away(make, monkeypatch):
    held = []
    monkeypatch.setattr(dmw, "start_derived", held.append)
    win = make(settle=False)
    QApplication.processEvents()
    _draw(win)                              # the first 15 cm image is not ready
    win.go_next()
    held.pop(0).run()
    QApplication.processEvents()
    win.go_prev()                           # shows the old contour
    while held:
        held.pop(0).run()
        QApplication.processEvents()
    assert _saved(win) == 2


def test_areas_follow_again_after_a_failed_job(make, monkeypatch):
    win = make()
    real, calls = dmw.generate_derived_layers, []

    def once_broken(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("disk full")
        return real(*a, **k)

    monkeypatch.setattr(dmw, "generate_derived_layers", once_broken)
    _draw(win)
    win._on_brush_save(); _settle()
    _draw(win, np.s_[200:220, 100:120])
    win._on_brush_save(); _settle()
    assert len(win.canvas.bbox_interaction.boxes) == 3 and _saved(win) == 3


# ---- server
@pytest.mark.parametrize("status, code, details, key", [
    (401, "UNAUTHORIZED", {}, "err_session_expired"),
    (403, "FORBIDDEN", {"reason": "NO_LABELING_TOOL_PERMISSION"}, "err_no_tool_permission")])
def test_a_refused_upload_says_what_to_do(make, monkeypatch, status, code, details, key):
    win, shown = make(), []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text, *a: shown.append(text))
    error = ViewerApiError(code, "refused", status, details)
    win._finish_upload({"timestamps": [], "uploaded": 0, "failed": [
        {"timestamps": [1], "error": str(error), "exception": error}]})
    assert len(shown) == 1 and i18n.tr(key) in shown[0]
    assert "UNAUTHORIZED" not in shown[0] and "FORBIDDEN" not in shown[0]


def test_a_redirect_to_another_host_carries_no_credentials():
    from labeling_tool.api.client import ViewerApiClient
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(dict(self.headers))
            if self.headers["Host"].startswith("127.0.0.1"):
                self.send_response(307)
                self.send_header("Location", f"http://localhost:{self.server.server_port}/x")
                self.end_headers()
                return
            body = b'{"sessions": []}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        client = ViewerApiClient(f"http://127.0.0.1:{srv.server_port}", "old-key", token="tok")
        client._s.trust_env = False
        client._s.get(f"{client.base_url}/api/viewer/sessions/", timeout=5)
    finally:
        srv.shutdown()
        srv.server_close()
    assert seen[0]["X-Viewer-Api-Key"] == "old-key" and seen[0]["Authorization"] == "Bearer tok"
    assert len(seen) == 2
    assert "X-Viewer-Api-Key" not in seen[1] and "Authorization" not in seen[1]


def test_a_config_that_cannot_be_read_is_not_overwritten(tmp_path, monkeypatch):
    from labeling_tool.ui import dialog_helpers as dh
    path = tmp_path / "config.json"
    path.write_text('{"base": "https://x", "apiKey": "k"', encoding="utf-8")   # cut short
    monkeypatch.setattr(dh, "CONFIG_PATH", path)
    with pytest.raises(ValueError):
        dh.save_user_id("kim")
    assert "apiKey" in path.read_text(encoding="utf-8")
