"""A photo the server no longer has can be looked at, not edited."""
import cv2
import numpy as np
import pytest
from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt, QThreadPool
from PyQt5.QtGui import QMouseEvent, QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from labeling_tool.core import i18n
from labeling_tool.session import mask_store, naming
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.derived_mask_worker import wait_for_derived
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])
_FILES = [naming.stitched_filename(n) for n in (1, 2)]
VIEW, BRUSH, SAM, BBOX = range(4)


class _Predictor:
    crop_px = 200

    def __init__(self):
        self.clicks = 0

    def set_image(self, bgr):
        self._hw = bgr.shape[:2]

    def predict(self, points, labels):
        self.clicks += 1
        mask = np.zeros(self._hw, np.uint8)
        mask[10:30, 10:30] = 255
        return mask


@pytest.fixture
def make_win(tmp_path):
    """Two photos with an AI mask; those in `gone` are not on the server."""
    wins = []

    def make(gone=(_FILES[0],)):
        ws = Workspace(root=tmp_path, session_id=45)
        ws.ensure()
        manifest = Manifest(session_id=45, base="")
        mask = np.zeros((200, 200), np.uint8)
        mask[80:120, 80:120] = 2
        for num, name in enumerate(_FILES, start=1):
            cv2.imwrite(str(ws.origin_dir / name), np.zeros((200, 200, 3), np.uint8))
            cv2.imwrite(str(ws.detected_dir / naming.detected_mask_filename(num)), mask)
            manifest.add(PhotoEntry(filename=name, timestamp=num, photo_id=num,
                                    report_photo_num=num, px_per_cm=1.0, surface="wall",
                                    server_missing=name in gone))
        win = ViewerMainWindow(ws, manifest, None)
        win.sam = _Predictor()
        win.canvas.set_sam_predictor(win.sam)
        win._btn_sam_toggle.setEnabled(True)
        win._refresh_tools()
        wins.append(win)
        win.show()
        _settle()
        return win

    yield make
    for win in wins:
        win.close()


def _settle():
    for _ in range(3):
        assert QThreadPool.globalInstance().waitForDone(10_000)
        wait_for_derived()
        QApplication.processEvents()


def _at(win, x, y):
    wx, wy = win.canvas.viewport.image_to_widget(x, y)
    return QPoint(round(wx), round(wy))


def _state(win):
    c = win.canvas
    return ({cid: m.copy() for cid, m in c.layers.items()},
            [repr(b) for b in c.bbox_interaction.boxes],
            list(c.bbox_interaction.in_progress_clicks),
            QPoint(c.viewport.offset))


def _same(a, b):
    return (a[0].keys() == b[0].keys()
            and all(np.array_equal(a[0][k], b[0][k]) for k in a[0])
            and a[1:] == b[1:])


def _move(win, pos, buttons=Qt.NoButton):
    """QTest.mouseMove does not reach the widget without a screen."""
    QApplication.sendEvent(win.canvas, QMouseEvent(
        QEvent.MouseMove, QPointF(pos), Qt.NoButton, buttons, Qt.NoModifier))


def _drag(win, button):
    c, start, end = win.canvas, _at(win, 60, 60), _at(win, 100, 100)
    QTest.mousePress(c, button, Qt.NoModifier, start)
    _move(win, end, button)
    QTest.mouseRelease(c, button, Qt.NoModifier, end)


@pytest.mark.parametrize("tool", [VIEW, BRUSH, SAM, BBOX])
def test_clicking_a_gone_photo_does_nothing_in_any_tool(make_win, tool):
    win = make_win()
    win.go_next(); _settle()
    win._tool_picker.setCurrentIndex(tool)            # chosen on a normal photo
    win.go_prev(); _settle()
    before = _state(win)
    for button in (Qt.LeftButton, Qt.RightButton):
        _drag(win, button)
    assert _same(before, _state(win))
    assert win.sam.clicks == 0
    assert not win._edited and not win._bbox_edited


def test_the_cursor_says_no_editing_and_goes_back(make_win):
    win = make_win()
    assert win.canvas.cursor().shape() == Qt.ForbiddenCursor
    _move(win, _at(win, 100, 100))
    assert win.canvas.cursor().shape() == Qt.ForbiddenCursor
    win.go_next(); _settle()
    assert win.canvas.cursor().shape() == Qt.ArrowCursor
    win.go_prev(); _settle()
    assert win.canvas.cursor().shape() == Qt.ForbiddenCursor


def test_the_tools_are_off_and_come_back_with_the_same_tool(make_win):
    win = make_win(gone=(_FILES[1],))
    win._tool_picker.setCurrentIndex(BRUSH)
    controls = (win._tool_picker, win.btn_save, win._btn_measure, win._surface_row)
    assert all(w.isEnabled() for w in controls)
    win.go_next(); _settle()
    assert not any(w.isEnabled() for w in controls)
    assert win.status.currentMessage() == i18n.tr("server_missing_tip")
    win.go_prev(); _settle()
    assert all(w.isEnabled() for w in controls)
    assert win.canvas.brush_mode


def test_opening_a_job_on_a_gone_photo_says_so(make_win):
    win = make_win()
    assert win.status.currentMessage() == i18n.tr("server_missing_tip")


def test_a_disabled_save_button_does_not_look_clickable(make_win):
    from labeling_tool.core.window.styles import STYLESHEET
    win = make_win(gone=(_FILES[1],))
    win.setStyleSheet(STYLESHEET)

    def fill():
        QApplication.processEvents()
        return win.btn_save.grab().toImage().pixelColor(8, win.btn_save.height() // 2).name()
    normal = fill()
    win.go_next(); _settle()
    assert fill() != normal


def test_shortcuts_and_handlers_change_nothing(make_win):
    win = make_win()
    before = _state(win)
    win._toggle_mode_shortcut(win._btn_brush_toggle)
    win._toggle_mode_shortcut(win._btn_bbox_toggle)
    assert not win.canvas.brush_mode and not win.canvas.bbox_mode
    for action in (win._on_undo, win._on_redo, win._on_confirm, win._on_escape,
                   win._on_bbox_delete, win._on_brush_reset, win._on_brush_save):
        action()
    _settle()
    assert _same(before, _state(win))
    assert not (win.output_dir / mask_store.mask_name(_FILES[0])).exists()
    win._on_surface_chosen("ceiling")
    assert win._manifest.get(_FILES[0]).surface_edit is None


def test_looking_closer_still_works(make_win):
    win = make_win()
    c = win.canvas
    scale = c.viewport.scale
    pos = QPointF(_at(win, 100, 100))
    QApplication.sendEvent(c, QWheelEvent(
        pos, QPointF(c.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, 120),
        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    assert c.viewport.scale > scale
    offset = QPoint(c.viewport.offset)
    _drag(win, Qt.MiddleButton)
    assert c.viewport.offset != offset
    assert c.cursor().shape() == Qt.ForbiddenCursor   # not left as a hand


def test_a_photo_that_goes_missing_on_screen_locks_and_keeps_the_work(make_win):
    """The refresh says it is gone in the middle of a stroke: what was drawn
    stays (on this PC), nothing more can be drawn."""
    win = make_win(gone=())
    win._tool_picker.setCurrentIndex(BRUSH)
    c = win.canvas
    QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, _at(win, 30, 30))
    win._mark_server_missing([1])
    assert not c._brushing and c.cursor().shape() == Qt.ForbiddenCursor
    drawn = _state(win)
    _move(win, _at(win, 150, 150), Qt.LeftButton)
    QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, _at(win, 150, 150))
    _drag(win, Qt.LeftButton)
    assert _same(drawn, _state(win))
    win.go_next(); _settle()
    assert (win.output_dir / mask_store.mask_name(_FILES[0])).exists()
    assert win._pending_upload_count() == 0


def test_a_photo_back_on_the_server_can_be_edited_again(make_win):
    win = make_win()
    win._manifest.get(_FILES[0]).server_missing = False
    win._apply_read_only()
    win._tool_picker.setCurrentIndex(BRUSH)
    _drag(win, Qt.LeftButton)
    assert win._edited.get(_FILES[0])
