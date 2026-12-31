"""End to end against a server that keeps the class contract: a class is
added on one PC (Korean UI, a staff account), a second PC (Chinese UI, an
outside labeler) syncs it and labels with every tool, and the upload
carries the class's pixel value and its area. Then the class is retired
and a third PC (English UI) still shows what was labelled with it.

Everything between the widgets and the fake server is the real code: the
add dialog, ViewerApiClient, the class sync worker, the canvas, save, the
upload worker and its read-back check.
"""
import cv2
import numpy as np
import pytest
from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt, QThreadPool
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMessageBox

from labeling_tool.core import classes as C
from labeling_tool.core import i18n
from labeling_tool.core.bbox import load_bboxes
from labeling_tool.session import mask_store, naming
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.tests import fake_viewer_server as F
from labeling_tool.ui.derived_mask_worker import wait_for_derived
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])
VIEW, BRUSH, SAM, BBOX = range(4)
SIZE = 200
SESSION = 45
_FILES = [naming.stitched_filename(n) for n in (1, 2)]
_NEW = {"ko": "곰팡이", "en": "Mold", "zh": "霉斑"}
NEW_ID = 7                      # the server's next free number after 3..6


def _settle(rounds=10):
    """Let finished background work (class sync, photo refresh, derived
    images) deliver its results: no waiting on the clock."""
    for _ in range(rounds):
        QThreadPool.globalInstance().waitForDone()
        wait_for_derived()
        QApplication.processEvents()


def _ai_mask():
    """What the AI found on every photo: a spalling outline and a crack."""
    mask = np.zeros((SIZE, SIZE), np.uint8)
    mask[40:101, 40] = mask[40:101, 100] = 2
    mask[40, 40:101] = mask[100, 40:101] = 2
    mask[150, 20:180] = 1
    return mask


class _PointPredictor:
    """The AI selection model, faked: a 10 x 10 block at each included
    point (the canvas hands over crop coordinates and wants a crop mask)."""
    def set_image(self, bgr):
        self._hw = bgr.shape[:2]

    def predict(self, points, labels):
        m = np.zeros(self._hw, np.uint8)
        for (x, y), label in zip(points, labels):
            if label:
                m[max(int(y) - 5, 0):int(y) + 5, max(int(x) - 5, 0):int(x) + 5] = 255
        return m


@pytest.fixture
def pcs(tmp_path, monkeypatch):
    """open_pc(name, language, token) -> the labeling window of one PC:
    its own job folder, class cache and UI language, one shared server."""
    server = F.FakeViewerServer()
    for num in (1, 2):
        server.add_photo(SESSION, num, num, 1.0)
    # the presigned PUT goes around the client's session, straight to "S3"
    monkeypatch.setattr("labeling_tool.api.client.requests.put",
                        lambda url, data=None, headers=None, timeout=None:
                        server.put_object(url, data, headers or {}))
    boxes = []
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, kind,
                            lambda *a, _k=kind, **k: boxes.append((_k, a[2])))
    from labeling_tool.core.sam import sam2_predictor
    monkeypatch.setattr(sam2_predictor, "models_available", lambda: True)
    wins = []

    def open_pc(name, language, token=None, api_key="", job=None):
        """`job`: an existing job folder (its saved masks stay) instead of
        a new one."""
        home = tmp_path / name
        monkeypatch.setattr(C, "cache_dir", lambda: home / "label-classes")
        monkeypatch.setattr(i18n, "_settings_home", lambda: home / "settings")
        i18n.set_language(language)
        ws = job or Workspace(root=home, session_id=SESSION)
        ws.ensure()
        manifest = Manifest(session_id=SESSION, base=F.BASE)
        for num, filename in enumerate(_FILES, start=1):
            if job is None:
                cv2.imwrite(str(ws.origin_dir / filename),
                            np.zeros((SIZE, SIZE, 3), np.uint8))
                cv2.imwrite(str(ws.detected_dir / naming.detected_mask_filename(num)),
                            _ai_mask())
            manifest.add(PhotoEntry(filename=filename, timestamp=num, photo_id=1000 + num,
                                    report_photo_num=num, px_per_cm=1.0))
        win = ViewerMainWindow(ws, manifest, server.client(token, api_key))
        wins.append(win)
        win.resize(1400, 900)
        win.show()
        _settle()
        win.canvas.set_sam_predictor(_PointPredictor())
        return win

    open_pc.server, open_pc.boxes = server, boxes
    yield open_pc
    i18n.set_language("ko")
    for win in wins:
        win.close()
    _settle()


def _at(win, x, y):
    wx, wy = win.canvas.viewport.image_to_widget(x + 0.5, y + 0.5)
    return QPoint(round(wx), round(wy))


def _click(win, x, y, button=Qt.LeftButton):
    QTest.mouseClick(win.canvas, button, Qt.NoModifier, _at(win, x, y))
    QApplication.processEvents()


def _drag(win, start, end):
    """One real brush stroke between two image points."""
    c = win.canvas
    QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, _at(win, *start))
    # The move is sent as an event of its own: QTest.mouseMove goes through
    # the platform's cursor, which the offscreen and CI platforms lack.
    QApplication.sendEvent(c, QMouseEvent(
        QEvent.MouseMove, QPointF(_at(win, *end)), Qt.NoButton, Qt.LeftButton,
        Qt.NoModifier))
    QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, _at(win, *end))
    QApplication.processEvents()


def _key(win, key, modifier=Qt.NoModifier):
    win.activateWindow()
    QTest.keyClick(win.canvas, key, modifier)
    QApplication.processEvents()


def _picker_names(win):
    combo = win._class_picker_brush.combo
    return [combo.itemText(i).split(None, 1)[1] for i in range(combo.count())]


def _add_through_the_dialog(win, monkeypatch, names):
    """Click "+", type the names into the real dialog, press its button."""
    from labeling_tool.ui import add_class_dialog as D

    def fill_and_accept(dlg):
        for lang, text in names.items():
            dlg.name_edits[lang].setText(text)
        assert dlg.buttons.button(dlg.buttons.Ok).isEnabled()
        dlg.accept()
        return dlg.Accepted
    monkeypatch.setattr(D.AddClassDialog, "exec_", fill_and_accept)
    win._tool_picker.setCurrentIndex(BRUSH)
    QApplication.processEvents()
    assert win._class_picker_brush.add_button.isVisible()
    win._class_picker_brush.add_button.click()
    QApplication.processEvents()


def _upload(win):
    win._on_upload()
    worker = win._upload_worker
    assert worker is not None, "the upload did not start"
    worker.wait()                               # the thread, not the clock
    _settle()
    assert win._upload_worker is None


def _stored_mask(server, timestamp):
    key = server.photos[SESSION][timestamp]["maskS3Key"]
    return cv2.imdecode(np.frombuffer(server.objects[key], np.uint8), cv2.IMREAD_UNCHANGED)


def _covered(boxes, x, y) -> bool:
    """Whether a repair area (a rotated rectangle) covers an image point."""
    return any(cv2.pointPolygonTest(box.corners().astype(np.float32), (x, y), False) >= 0
               for box in boxes)


def _label_with_every_tool(win, cid):
    """Brush, exclusivity, undo / redo, fill, AI selection, hide / show:
    everything the tool does with an area class, done with `cid`."""
    c = win.canvas
    win._tool_picker.setCurrentIndex(BRUSH)
    win._spn_brush_size.setValue(6)
    QApplication.processEvents()
    assert c.current_class_id == cid and c.class_registry.is_area(cid)

    # brush: a stroke in free space
    _drag(win, (120, 20), (180, 20))
    assert c.layers[cid][20, 150] == 255
    assert win._edited.get(_FILES[0])

    # one pixel, one area class: a stroke over the spalling outline takes it
    assert c.layers[2][70, 40] == 255
    _drag(win, (30, 70), (50, 70))
    assert c.layers[cid][70, 40] == 255 and c.layers[2][70, 40] == 0
    # undo puts both layers back, redo takes the pixel again
    _key(win, Qt.Key_Z, Qt.ControlModifier)
    assert c.layers[cid][70, 40] == 0 and c.layers[2][70, 40] == 255
    assert c.layers[cid][20, 150] == 255, "only the last stroke"
    _key(win, Qt.Key_Y, Qt.ControlModifier)
    assert c.layers[cid][70, 40] == 255 and c.layers[2][70, 40] == 0

    # the crack stays on top of an area drawn across it
    _drag(win, (100, 140), (100, 160))
    assert c.layers[1][150, 100] == 255 and c.layers[cid][145, 100] == 255

    # fill (G): the inside of the spalling outline, in this class
    assert win._btn_fill.isEnabled()
    _key(win, Qt.Key_G)
    assert c.fill_mode
    _click(win, 75, 75)
    assert (c.layers[cid][55:95, 55:95] == 255).all()
    assert c.layers[2][40, 70] == 255, "the outline itself is not written over"
    _key(win, Qt.Key_Z, Qt.ControlModifier)
    assert c.layers[cid][75, 75] == 0
    _key(win, Qt.Key_Y, Qt.ControlModifier)
    assert c.layers[cid][75, 75] == 255
    _key(win, Qt.Key_G)
    assert not c.fill_mode

    # hide: display only; an edit of the hidden class shows it again
    box = win._class_toggles.box(cid)
    px = _at(win, 75, 75)
    assert c.grab().toImage().pixelColor(px).rgb() != 0xFF000000
    box.click()
    assert cid in c.hidden_classes and c.layers[cid][75, 75] == 255
    assert c.grab().toImage().pixelColor(px).rgb() == 0xFF000000

    # AI selection: unconfirmed in the class's colour, written on Enter
    win._tool_picker.setCurrentIndex(SAM)
    QApplication.processEvents()
    assert win._class_picker_sam.current_class() == cid
    _click(win, 170, 60)
    assert c.has_sam_preview() and c.layers[cid][60, 170] == 0
    assert cid not in c.hidden_classes and box.isChecked(), "shown again for the edit"
    _key(win, Qt.Key_Return)
    assert not c.has_sam_preview() and c.layers[cid][60, 170] == 255
    assert c.layers[2][60, 170] == 0 and c.layers[1][60, 170] == 0
    _key(win, Qt.Key_Z, Qt.ControlModifier)
    assert c.layers[cid][60, 170] == 0
    _key(win, Qt.Key_Y, Qt.ControlModifier)
    assert c.layers[cid][60, 170] == 255
    win._tool_picker.setCurrentIndex(VIEW)
    QApplication.processEvents()


def test_a_class_added_on_one_pc_is_labelled_and_uploaded_from_another(pcs, monkeypatch):
    server = pcs.server

    # ---- PC A: Korean, a staff account adds the class ----------------
    a = pcs("pc-a", "ko", F.STAFF_TOKEN)
    assert _picker_names(a) == ["균열", "박리", "백태", "누수", "철근 노출", "타일 탈락"]
    _add_through_the_dialog(a, monkeypatch, _NEW)
    assert sorted(server.classes) == [1, 2, 3, 4, 5, 6, NEW_ID]
    assert server.classes[NEW_ID]["names"] == _NEW
    assert a.canvas.current_class_id == NEW_ID and _picker_names(a)[-1] == "곰팡이"
    assert pcs.boxes == []
    # the same class by its Chinese name: nothing new, selected, and said
    a._set_current_class(1)
    _add_through_the_dialog(a, monkeypatch, {"ko": " 霉斑 "})
    assert sorted(server.classes) == [1, 2, 3, 4, 5, 6, NEW_ID]
    assert a.canvas.current_class_id == NEW_ID
    assert pcs.boxes == [("information", i18n.tr("class_add_exists", cat="곰팡이"))]
    pcs.boxes.clear()
    a.close()

    # ---- PC B: Chinese, an outside labeler ---------------------------
    b = pcs("pc-b", "zh", F.LABELER_TOKEN)
    assert b._class_sync_status == "ok"
    assert _picker_names(b) == ["裂缝", "剥落", "白华", "渗水", "钢筋外露", "瓷砖脱落", "霉斑"]
    assert b._class_toggles.box(NEW_ID).property("class_name") == "霉斑"
    b._tool_picker.setCurrentIndex(BRUSH)
    QApplication.processEvents()
    assert b._class_picker_brush.add_button.isHidden(), "a labeler only chooses"
    assert not b.class_registry.can_add
    _key(b, Qt.Key_7)                           # the class's number key
    assert b.canvas.current_class_id == NEW_ID
    assert b.status.currentMessage() == "种类：霉斑"

    before = list(b.canvas.bbox_interaction.boxes)
    assert before, "fitted to the AI result on opening"
    _label_with_every_tool(b, NEW_ID)
    _upload(b)
    assert [kind for kind, _text in pcs.boxes] == ["information"], pcs.boxes
    pcs.boxes.clear()

    # what is on the PC: the saved mask, the derived images, the repair areas
    name = mask_store.mask_name(_FILES[0])
    saved = cv2.imread(str(b.output_dir / name), cv2.IMREAD_UNCHANGED)
    assert saved[20, 150] == NEW_ID                 # brush
    assert saved[70, 40] == NEW_ID                  # taken from the spalling outline
    assert saved[75, 75] == NEW_ID                  # fill
    assert saved[60, 170] == NEW_ID                 # AI selection
    assert saved[145, 100] == NEW_ID and saved[150, 100] == 1, "the crack stays on top"
    assert saved[40, 70] == 2 and saved[150, 30] == 1 and saved[5, 5] == 0
    highlight = cv2.imread(str(b.highlight_dir / name), cv2.IMREAD_UNCHANGED)
    assert highlight[75, 75] == NEW_ID and highlight[20, 150] == NEW_ID
    repair15 = cv2.imread(str(b.repair15_dir / name), cv2.IMREAD_UNCHANGED)
    # the 15 cm boundary (15 px here) is drawn around the new class's
    # damage as around any other: the stroke at rows 17..23 pads to row 38
    assert repair15[20, 150] == 255 and repair15[35, 150] == 255
    assert repair15[125, 190] == 0, "and not where nothing is labelled"
    areas = load_bboxes(b.output_dir / mask_store.bbox_name(_FILES[0]))
    assert not _covered(before, 150, 20), "before, no repair area reached up there"
    assert _covered(areas, 150, 20), "repair areas were fitted to the new damage"
    assert _covered(areas, 170, 60) and _covered(areas, 75, 75)

    # what the server has: the same pixel values, and the class's area
    photo = server.photos[SESSION][1]
    stored = _stored_mask(server, 1)
    assert (stored == saved).all()
    count = int((stored == NEW_ID).sum())
    assert count > 1500
    assert photo["classAreas"] == [
        {"classId": NEW_ID, "areaMm2": pytest.approx(count * 100.0), "pixelCount": count}]
    assert photo["crackMetrics"]["metricsSource"] == "user_edit"
    assert len(photo["repairAreas"]) == len(areas)
    assert b._manifest.get(_FILES[0]).synced
    assert server.objects[photo["highlightS3Key"]] and server.objects[photo["repair15S3Key"]]

    # ---- the class is retired on the server --------------------------
    server.retire(NEW_ID)
    # PC B has not heard of it; another edit and upload keep pixels and area
    b._tool_picker.setCurrentIndex(BRUSH)
    b._set_current_class(2)
    _drag(b, (20, 185), (60, 185))
    _upload(b)
    assert [kind for kind, _text in pcs.boxes] == ["information"], pcs.boxes
    stored = _stored_mask(server, 1)
    assert stored[185, 40] == 2 and int((stored == NEW_ID).sum()) == count
    assert server.photos[SESSION][1]["classAreas"] == [
        {"classId": NEW_ID, "areaMm2": pytest.approx(count * 100.0), "pixelCount": count}]
    job_b = b._ws
    b.close()

    # ---- PC C: English, the same job folder after the retirement -----
    c = pcs("pc-c", "en", F.LABELER_TOKEN, job=job_b)
    assert _picker_names(c) == ["Crack", "Spalling", "Efflorescence", "Water leakage",
                                "Exposed rebar", "Tile detachment"]
    assert c.class_registry.is_retired(NEW_ID)
    assert c._class_toggles.class_ids() == [1, 2, 3, 4, 5, 6, NEW_ID]
    assert c._class_toggles.box(NEW_ID).property("class_name") == "Mold"
    assert c.canvas.layers[NEW_ID][75, 75] == 255
    assert c.canvas.class_registry.rgb(NEW_ID) == C.hex_to_rgb(server.retired[NEW_ID]["color"])
    _key(c, Qt.Key_7)
    assert c.canvas.current_class_id != NEW_ID, "the number key finds no seventh class"
    c._show_image(1)
    _settle()
    assert c._class_toggles.class_ids() == [1, 2, 3, 4, 5, 6], "photo 2 has none of it"


def test_a_labeler_who_tries_to_add_gets_a_plain_refusal(pcs, monkeypatch):
    """The + is hidden for this account, but the account may lose the
    permission between the list and the click: the server's 403 is said
    plainly and the + goes."""
    b = pcs("pc-b", "en", F.STAFF_TOKEN)
    pcs.server.accounts[F.STAFF_TOKEN]["staff"] = False
    _add_through_the_dialog(b, monkeypatch, _NEW)
    assert pcs.boxes == [("warning", i18n.tr("class_add_no_permission"))]
    assert b._class_picker_brush.add_button.isHidden()
    assert sorted(pcs.server.classes) == [1, 2, 3, 4, 5, 6]


def test_a_key_only_sign_in_cannot_add_and_still_uploads(pcs):
    win = pcs("pc-k", "ko", api_key=F.API_KEY)  # a key an older version saved
    assert win._class_sync_status == "ok" and win.class_registry.ids() == [1, 2, 3, 4, 5, 6]
    win._tool_picker.setCurrentIndex(BRUSH)
    QApplication.processEvents()
    assert win._class_picker_brush.add_button.isHidden()
    win._set_current_class(4)
    win._spn_brush_size.setValue(6)
    _drag(win, (120, 20), (180, 20))
    _upload(win)
    areas = pcs.server.photos[SESSION][1]["classAreas"]
    assert [a["classId"] for a in areas] == [4]
    assert areas[0]["pixelCount"] == int((_stored_mask(pcs.server, 1) == 4).sum())
