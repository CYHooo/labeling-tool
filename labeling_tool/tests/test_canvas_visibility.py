"""Class visibility toggles are display only: a hidden class is not drawn,
is still saved, and shows again as soon as it is edited."""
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
        m[40:60, 40:60] = 255
        return m


def _canvas():
    c = ImageCanvas()
    c.resize(200, 200)
    c.set_class_registry(REG)
    crack = np.zeros((100, 100), np.uint8); crack[10:20, 10:90] = 255
    spall = np.zeros((100, 100), np.uint8); spall[60:90, 10:90] = 255
    c.set_image_layers(np.zeros((100, 100, 3), np.uint8), {1: crack, 2: spall})
    c.shown = []
    c.class_shown.connect(c.shown.append)
    return c


def _colour_at(c, x, y):
    image = c.grab().toImage().convertToFormat(QImage.Format_RGB32)
    wx, wy = c.viewport.image_to_widget(x, y)
    return image.pixelColor(int(wx), int(wy))


def _click(c, x, y, button=Qt.LeftButton):
    wx, wy = c.viewport.image_to_widget(x, y)
    c.mousePressEvent(_Event(wx, wy, button))
    c.mouseReleaseEvent(_Event(wx, wy, button))


def test_a_hidden_class_is_not_drawn_and_the_others_are():
    c = _canvas()
    assert _colour_at(c, 50, 15).red() > 100 and _colour_at(c, 50, 75).green() > 100
    c.set_class_visible(1, False)
    assert _colour_at(c, 50, 15).red() < 30, "the crack is hidden"
    assert _colour_at(c, 50, 75).green() > 100
    c.set_class_visible(1, True)
    assert _colour_at(c, 50, 15).red() > 100


def test_hiding_changes_no_mask():
    c = _canvas()
    before = {k: m.copy() for k, m in c.layers.items()}
    c.set_class_visible(1, False)
    c.set_class_visible(2, False)
    assert all(np.array_equal(before[k], c.layers[k]) for k in before)
    assert not c.is_class_visible(1) and c.is_class_visible(3)


def test_a_brush_stroke_shows_its_hidden_class():
    c = _canvas()
    c.set_class_visible(2, False)
    c.brush_mode = True
    c.current_class_id = 2
    _click(c, 50, 40)
    assert c.is_class_visible(2) and c.shown == [2]
    _click(c, 52, 40)
    assert c.shown == [2], "told once, not on every stroke"


def test_erasing_shows_the_hidden_class_too():
    c = _canvas()
    c.set_class_visible(2, False)
    c.brush_mode = True
    c.current_class_id = 2
    _click(c, 50, 75, Qt.RightButton)
    assert c.is_class_visible(2)


def test_an_ai_selection_shows_its_hidden_class():
    c = _canvas()
    c.set_sam_predictor(_Predictor())
    c.set_sam_mode(True)
    c.current_class_id = 3
    c.set_class_visible(3, False)
    _click(c, 50, 50)
    assert c.is_class_visible(3) and c.shown == [3]


def test_other_hidden_classes_stay_hidden_while_one_is_edited():
    c = _canvas()
    c.set_class_visible(1, False)
    c.brush_mode = True
    c.current_class_id = 2
    _click(c, 50, 40)
    assert not c.is_class_visible(1) and c.shown == []


def test_visibility_survives_a_photo_change():
    c = _canvas()
    c.set_class_visible(1, False)
    c.set_image_layers(np.zeros((100, 100, 3), np.uint8), {})
    assert not c.is_class_visible(1)
