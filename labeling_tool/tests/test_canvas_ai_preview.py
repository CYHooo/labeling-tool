"""An unconfirmed AI selection is drawn in the chosen class's colour (the
crack red), with a light outline that tells it from saved labels; and the
canvas can swap in other masks (the AI result) as one undoable edit."""
import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication

from labeling_tool.core.canvas.image_canvas import ImageCanvas
from labeling_tool.core.classes import ClassRegistry, LabelClass

_app = QApplication.instance() or QApplication([])
REG = ClassRegistry([LabelClass(3, "백태", "area", "#3C8CFF")])


class _Event:
    def __init__(self, x, y, button=Qt.LeftButton):
        self._x, self._y, self._b = x, y, button
    def x(self): return self._x
    def y(self): return self._y
    def button(self): return self._b
    def modifiers(self): return Qt.NoModifier


class _Predictor:
    crop_px = 100

    def set_image(self, bgr):
        self._hw = bgr.shape[:2]

    def predict(self, points, labels):
        m = np.zeros(self._hw, np.uint8)
        m[30:70, 30:70] = 255
        return m


def _canvas(layers=None):
    c = ImageCanvas()
    c.resize(400, 400)
    c.set_class_registry(REG)
    c.set_image_layers(np.zeros((100, 100, 3), np.uint8), layers or {})
    c.set_sam_predictor(_Predictor())
    return c


def _select(c, cid):
    c.set_sam_mode(True)
    c.current_class_id = cid
    wx, wy = c.viewport.image_to_widget(98, 98)       # the point's dot out of the way
    c.mousePressEvent(_Event(wx, wy))
    assert c.has_sam_preview()


def _pixel(c, x, y):
    image = c.grab().toImage().convertToFormat(QImage.Format_RGB32)
    wx, wy = c.viewport.image_to_widget(x, y)
    return image.pixelColor(int(wx), int(wy))


def _hue_of(colour):
    return max(("red", "green", "blue"), key=lambda n: getattr(colour, n)())


def test_the_selection_is_drawn_in_the_chosen_class_colour():
    c = _canvas()
    for cid, hue in ((1, "red"), (2, "green"), (3, "blue")):
        c.cancel_sam()
        _select(c, cid)
        assert _hue_of(_pixel(c, 50, 50)) == hue, cid


def test_changing_the_area_class_recolours_the_selection():
    c = _canvas()
    _select(c, 2)
    c.current_class_id = 3
    c.update()
    assert _hue_of(_pixel(c, 50, 50)) == "blue"


def _is_outline(colour):
    return min(colour.red(), colour.green(), colour.blue()) > 200


def test_an_outline_tells_the_selection_from_a_saved_label():
    c = _canvas()
    _select(c, 2)
    image = c.grab().toImage().convertToFormat(QImage.Format_RGB32)
    wy = int(c.viewport.image_to_widget(50, 50)[1])
    x_in = int(c.viewport.image_to_widget(50, 50)[0])
    row = [image.pixelColor(x, wy) for x in range(0, x_in)]
    assert any(_is_outline(p) for p in row), "a light line around the selection"
    assert not _is_outline(image.pixelColor(x_in, wy)), "its inside keeps the class colour"
    # once confirmed it is a label like any other: no outline
    assert c.commit_sam()
    image = c.grab().toImage().convertToFormat(QImage.Format_RGB32)
    assert not any(_is_outline(image.pixelColor(x, wy)) for x in range(0, x_in))
    assert _hue_of(image.pixelColor(x_in, wy)) == "green"


# ---------------------------------------------------------------- replace_layers
def test_replacing_the_masks_is_one_undoable_edit():
    start = np.zeros((100, 100), np.uint8); start[10:20, 10:20] = 255
    c = _canvas({2: start, 3: start.copy()})
    edits = []
    c.mask_edited.connect(lambda: edits.append(1))
    ai = np.zeros((100, 100), np.uint8); ai[50:60, 50:60] = 255
    assert c.replace_layers({1: ai})
    assert np.array_equal(c.layers[1], ai)
    assert not c.layers[2].any() and not c.layers[3].any()
    assert edits == [1]
    assert c.undo()
    assert np.array_equal(c.layers[2], start) and np.array_equal(c.layers[3], start)
    assert not c.layers[1].any() and not c.can_undo()
    assert c.redo() and np.array_equal(c.layers[1], ai)


def test_replacing_with_the_same_masks_is_no_edit():
    start = np.zeros((100, 100), np.uint8); start[10:20, 10:20] = 255
    c = _canvas({2: start})
    edits = []
    c.mask_edited.connect(lambda: edits.append(1))
    assert not c.replace_layers({2: start.copy()})
    assert edits == [] and not c.can_undo()


def test_replacing_keeps_earlier_undo_steps_and_drops_the_selection():
    c = _canvas()
    c.brush_mode = True
    wx, wy = c.viewport.image_to_widget(20, 20)
    c.mousePressEvent(_Event(wx, wy)); c.mouseReleaseEvent(_Event(wx, wy))
    stroke = c.layers[1].copy()
    c.brush_mode = False
    _select(c, 2)
    assert c.replace_layers({})
    assert not c.has_sam_preview() and not c.layers[1].any() and not c.layers[2].any()
    assert c.undo() and np.array_equal(c.layers[1], stroke)
    assert c.undo() and not c.layers[1].any()


def test_a_read_only_photo_is_not_replaced():
    start = np.zeros((100, 100), np.uint8); start[10:20, 10:20] = 255
    c = _canvas({2: start})
    c.set_read_only(True)
    assert not c.replace_layers({})
    assert c.layers[2].any()
