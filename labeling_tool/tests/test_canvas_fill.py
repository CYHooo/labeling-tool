"""The fill tool ("채우기"): one click floods a closed region with the
current area class. Every labelled pixel is a border; a region that reaches
the photo's edge is not closed and nothing changes."""
import time

import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from labeling_tool.core.canvas import fill
from labeling_tool.core.canvas.image_canvas import ImageCanvas
from labeling_tool.core.canvas.mask_history import MaskHistory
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


def _ring(layer, y0, y1, x0, x1, value=255):
    """A one-pixel rectangle outline."""
    layer[y0, x0:x1 + 1] = value
    layer[y1, x0:x1 + 1] = value
    layer[y0:y1 + 1, x0] = value
    layer[y0:y1 + 1, x1] = value


def _canvas(size=(100, 100)):
    c = ImageCanvas()
    c.resize(200, 200)
    c.set_class_registry(REG)
    c.set_image_layers(np.zeros((*size, 3), np.uint8), {})
    c.brush_mode = True
    c.fill_mode = True
    c.current_class_id = 2
    c.notices = []
    c.fill_refused.connect(c.notices.append)
    c.edits = []
    c.mask_edited.connect(lambda: c.edits.append(1))
    return c


def _click(c, x, y, button=Qt.LeftButton):
    wx, wy = c.viewport.image_to_widget(x + 0.5, y + 0.5)
    c.mousePressEvent(_Event(wx, wy, button))
    c.mouseReleaseEvent(_Event(wx, wy, button))


# ---------------------------------------------------------------- the pure function
def test_a_closed_region_is_found_with_its_rectangle():
    barrier = np.zeros((50, 60), np.uint8)
    _ring(barrier, 10, 30, 20, 40)
    result = fill.closed_region(barrier, 25, 15)
    assert result is not None
    x0, y0, region = result
    assert (x0, y0) == (21, 11) and region.shape == (19, 19) and region.all()


def test_a_region_touching_the_edge_is_not_closed():
    barrier = np.zeros((50, 60), np.uint8)
    _ring(barrier, 10, 30, 20, 40)
    assert fill.closed_region(barrier, 5, 5) is fill.OPEN
    barrier[:] = 0
    barrier[10:30, 20] = 255                 # a line closes nothing
    assert fill.closed_region(barrier, 30, 15) is fill.OPEN


def test_a_labelled_pixel_is_no_place_to_fill():
    barrier = np.zeros((50, 60), np.uint8)
    _ring(barrier, 10, 30, 20, 40)
    assert fill.closed_region(barrier, 20, 10) is None
    assert fill.closed_region(barrier, -1, 10) is None        # beside the photo
    assert fill.closed_region(barrier, 60, 10) is None


def test_a_one_pixel_diagonal_border_holds_the_fill():
    barrier = np.zeros((40, 40), np.uint8)
    for i in range(11):                      # a diamond drawn pixel by pixel
        barrier[10 + i, 20 - i] = barrier[10 + i, 20 + i] = 255
        barrier[30 - i, 20 - i] = barrier[30 - i, 20 + i] = 255
    x0, y0, region = fill.closed_region(barrier, 20, 20)
    assert not region[0, 0]                  # the rectangle's corner is outside
    assert region.sum() < 21 * 21 / 2 + 21   # only the diamond's inside


def test_a_fill_stops_at_islands_inside_the_region():
    barrier = np.zeros((50, 60), np.uint8)
    _ring(barrier, 5, 45, 5, 55)
    barrier[20:25, 20:25] = 255              # labelled before: stays out
    x0, y0, region = fill.closed_region(barrier, 10, 10)
    assert not region[20 - y0:25 - y0, 20 - x0:25 - x0].any()
    assert region.sum() == 39 * 49 - 25


# ---------------------------------------------------------------- on the canvas
def test_a_click_inside_a_closed_outline_fills_it_with_the_current_class():
    c = _canvas()
    _ring(c.layers[2], 10, 40, 10, 40)
    _click(c, 25, 25)
    assert (c.layers[2][10:41, 10:41] == 255).all()
    assert c.layers[2].sum() == 31 * 31 * 255
    assert c.edits and c.notices == []


def test_an_open_region_changes_nothing_and_says_so():
    c = _canvas()
    c.layers[2][10, 10:40] = 255
    before = {k: m.copy() for k, m in c.layers.items()}
    _click(c, 25, 25)
    assert all(np.array_equal(before[k], c.layers[k]) for k in before)
    assert c.notices == ["fill_not_closed"]
    assert not c.edits and not c.can_undo()


def test_a_click_on_a_labelled_pixel_does_nothing_and_says_nothing():
    c = _canvas()
    _ring(c.layers[2], 10, 40, 10, 40)
    c.layers[1][25, 25] = 255
    before = {k: m.copy() for k, m in c.layers.items()}
    for x, y in ((10, 10), (25, 25)):
        _click(c, x, y)
    assert all(np.array_equal(before[k], c.layers[k]) for k in before)
    assert c.notices == [] and not c.edits


def test_filling_a_hole_closes_it():
    c = _canvas()
    c.layers[2][10:41, 10:41] = 255
    c.layers[2][20:30, 20:30] = 0            # a hole in the area
    _click(c, 25, 25)
    assert (c.layers[2][10:41, 10:41] == 255).all()


def test_any_class_is_a_border_and_classes_stay_exclusive():
    c = _canvas()
    _ring(c.layers[1], 10, 40, 10, 40)       # a crack outline
    c._ensure_layer(3)[20:25, 20:25] = 255   # another area inside
    crack, other = c.layers[1].copy(), c.layers[3].copy()
    c.current_class_id = 2
    _click(c, 12, 12)
    assert np.array_equal(c.layers[1], crack), "the crack layer is never written"
    assert np.array_equal(c.layers[3], other)
    assert not (c.layers[2] & c.layers[3]).any() and not (c.layers[2] & c.layers[1]).any()
    assert c.layers[2][11:40, 11:40].sum() == (29 * 29 - 25) * 255


def test_the_crack_is_never_filled():
    c = _canvas()
    _ring(c.layers[2], 10, 40, 10, 40)
    c.current_class_id = 1
    before = c.layers[1].copy()
    _click(c, 25, 25)
    assert np.array_equal(c.layers[1], before) and not c.edits


def test_a_fill_is_one_undo_step():
    c = _canvas()
    _ring(c.layers[2], 10, 40, 10, 40)
    outline = c.layers[2].copy()
    _click(c, 25, 25)
    filled = c.layers[2].copy()
    assert c.undo() and np.array_equal(c.layers[2], outline)
    assert c.redo() and np.array_equal(c.layers[2], filled)
    assert not c.can_redo()


def test_undo_keeps_only_the_filled_rectangle():
    c = _canvas(size=(2000, 3000))
    _ring(c.layers[2], 100, 140, 100, 160)
    _click(c, 120, 120)
    assert 0 < c._history.stored_bytes() <= 2 * 39 * 59


def test_the_right_button_still_erases_while_filling():
    c = _canvas()
    c.layers[2][10:41, 10:41] = 255
    c.brush_size = 3
    _click(c, 25, 25, Qt.RightButton)
    assert c.layers[2][25, 25] == 0 and c.layers[2][12, 12] == 255


def test_a_hidden_class_shows_again_when_it_is_filled():
    c = _canvas()
    shown = []
    c.class_shown.connect(shown.append)
    c.set_class_visible(2, False)
    _ring(c.layers[2], 10, 40, 10, 40)
    _click(c, 25, 25)
    assert c.is_class_visible(2) and shown == [2]


def test_nothing_is_filled_on_a_read_only_photo():
    c = _canvas()
    _ring(c.layers[2], 10, 40, 10, 40)
    before = c.layers[2].copy()
    c.set_read_only(True)
    _click(c, 25, 25)
    assert np.array_equal(c.layers[2], before)


def test_the_history_takes_a_ready_made_patch():
    history = MaskHistory()
    layer = np.zeros((10, 10), np.uint8)
    before = layer[2:4, 3:6].copy()
    layer[2:4, 3:6] = 255
    assert history.record_patch(2, 2, 3, before, layer[2:4, 3:6])
    masks = {2: layer}
    assert history.undo(masks) and not layer.any()
    assert history.redo(masks) and layer[2:4, 3:6].all()
    assert not history.record_patch(2, 2, 3, before, before)      # no change


# ---------------------------------------------------------------- speed
def _best_of(action, runs=3):
    """The fastest of a few runs, by a clock of the test's own (a busy
    build machine slows single runs)."""
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        action()
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.parametrize("closed", [True, False])
def test_a_panorama_fills_well_under_a_second(closed):
    c = _canvas(size=(4000, 10000))
    if closed:
        _ring(c.layers[2], 5, 3994, 5, 9994)          # nearly the whole photo
    else:
        c.layers[2][2000, 100:9900] = 255
    clean = c.layers[2].copy()

    def run():
        c.layers[2][:] = clean
        c._reset_history()
        _click(c, 5000, 1000)
    # a whole-photo flood takes about 0.1 s here; half a second leaves room
    assert _best_of(run) < 0.5
    assert bool(c.layers[2][1000, 5000]) is closed
