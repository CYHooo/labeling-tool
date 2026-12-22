import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from labeling_tool.core.canvas.image_canvas import ImageCanvas
from labeling_tool.core.sam.crack_trace import TraceTooFar

_app = QApplication.instance() or QApplication([])


class _FakePredictor:
    """Returns a fixed block mask; records that set_image ran once."""
    def __init__(self):
        self.set_image_calls = 0
        self.last_points = None

    def set_image(self, bgr):
        self.set_image_calls += 1
        self._hw = bgr.shape[:2]

    def predict(self, points, labels):
        self.last_points = (list(points), list(labels))
        h, w = self._hw
        m = np.zeros((h, w), np.uint8)
        m[10:20, 10:30] = 255
        return m


class _LeftClick:
    def __init__(self, x, y):
        self._x, self._y = x, y
    def x(self): return self._x
    def y(self): return self._y
    def button(self): return Qt.LeftButton
    def modifiers(self): return Qt.NoModifier


class _RightClick(_LeftClick):
    def button(self): return Qt.RightButton


def _canvas():
    c = ImageCanvas()
    c.resize(120, 80)
    c.set_image(np.full((80, 120, 3), 50, np.uint8), None, None)
    return c


def test_sam_first_click_sets_image_then_predicts():
    c = _canvas()
    pred = _FakePredictor()
    c.set_sam_predictor(pred)
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))     # image coords ~ widget coords here
    assert pred.set_image_calls == 1          # lazy encode on first click
    assert c.has_sam_preview()
    assert c._sam_labels[-1] == 1             # left = foreground


def test_sam_right_click_is_background_point():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    c.mousePressEvent(_RightClick(40, 40))
    assert c._sam_labels == [1, 0]
    assert c._sam_predictor.set_image_calls == 1   # not re-encoded on 2nd click


def test_commit_writes_into_spalling_only():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.current_class_id = 2                     # spalling
    c.mousePressEvent(_LeftClick(15, 15))
    edited = []
    c.mask_edited.connect(lambda: edited.append(1))
    ok = c.commit_sam()
    assert ok
    assert int((c.brush_mask_spalling > 0).sum()) == 10 * 20   # the block
    assert int((c.brush_mask_crack > 0).sum()) == 0            # crack untouched
    assert not c.has_sam_preview()                             # cleared after commit
    assert edited                                              # mask_edited emitted


def test_cancel_clears_without_writing():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    c.cancel_sam()
    assert not c.has_sam_preview()
    assert int((c.brush_mask_spalling > 0).sum()) == 0


def test_image_switch_clears_sam_state():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    c.set_image(np.full((80, 120, 3), 70, np.uint8), None, None)
    assert not c.has_sam_preview()
    assert c._sam_points == [] and c._sam_encoded_crop is None   # re-encode on the new image


def test_sam_noop_without_predictor():
    c = _canvas()                              # no predictor injected
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))      # must not raise
    assert not c.has_sam_preview()


def test_undo_removes_last_point_and_repredicts():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    c.mousePressEvent(_RightClick(40, 40))
    assert c._sam_labels == [1, 0] and c.has_sam_preview()
    assert c.undo_sam_point() is True          # drop the right-click
    assert c._sam_labels == [1]
    assert c.has_sam_preview()                  # still has the first point's preview


def test_undo_last_point_clears_preview():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    assert c.undo_sam_point() is True
    assert c._sam_points == [] and not c.has_sam_preview()   # back to empty
    assert c.undo_sam_point() is False         # nothing left to undo


def test_set_image_conforms_mismatched_mask_to_origin():
    """A loaded mask a few px off from the stitched origin must be conformed to
    the origin size, else SAM/brush/save layers desync."""
    c = ImageCanvas(); c.resize(120, 80)
    origin = np.full((80, 120, 3), 50, np.uint8)
    spall = np.zeros((88, 120), np.uint8)      # 8px taller than origin
    spall[5:10, 5:15] = 255
    c.set_image(origin, None, spall)
    assert c.brush_mask_spalling.shape == (80, 120)
    assert c.brush_mask_crack.shape == (80, 120)


def test_sam_commit_when_loaded_mask_mismatched_origin():
    """Regression: commit_sam boolean-index used to crash with IndexError when
    the loaded spalling mask height != origin height."""
    c = ImageCanvas(); c.resize(120, 80)
    origin = np.full((80, 120, 3), 50, np.uint8)
    spall = np.zeros((88, 120), np.uint8)      # mismatched -> boolean-index mismatch
    c.set_image(origin, None, spall)
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.current_class_id = 2                     # spalling
    c.mousePressEvent(_LeftClick(15, 15))
    assert c.has_sam_preview()
    assert c.commit_sam() is True              # no IndexError
    assert int((c.brush_mask_spalling > 0).sum()) >= 200


def test_sam_crop_maps_preview_to_full_image(monkeypatch):
    import labeling_tool.core.canvas.image_canvas as IC
    monkeypatch.setattr(IC, "SAM_CROP_PX", 64)
    c = ImageCanvas(); c.resize(200, 200)
    c.set_image(np.full((200, 200, 3), 30, np.uint8), None, None)
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.current_class_id = 2                     # spalling
    c._sam_add_point(100, 100, 1)                 # image coords; crop centered here
    assert c._sam_crop == (68, 68, 132, 132)      # 64-window around (100,100)
    ys, xs = np.where(c._sam_preview > 0)
    # _FakePredictor puts a block at crop-local [10:20, 10:30]; +offset (68,68)
    assert (int(ys.min()), int(ys.max())) == (78, 87)
    assert (int(xs.min()), int(xs.max())) == (78, 97)
    assert c.commit_sam() is True
    assert int((c.brush_mask_spalling > 0).sum()) == 10 * 20   # placed, not whole image


def test_sam_crop_small_image_uses_whole(monkeypatch):
    import labeling_tool.core.canvas.image_canvas as IC
    monkeypatch.setattr(IC, "SAM_CROP_PX", 1024)   # image (120x80) < side -> whole
    c = ImageCanvas(); c.resize(120, 80)
    c.set_image(np.full((80, 120, 3), 30, np.uint8), None, None)
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c._sam_add_point(60, 40, 1)
    assert c._sam_crop == (0, 0, 120, 80)
    assert c.has_sam_preview()


def test_sam_multiblock_accumulates(monkeypatch):
    """A positive click beyond the current crop re-crops there but KEEPS the
    previous region — multiple blocks accumulate in the preview."""
    import labeling_tool.core.canvas.image_canvas as IC
    monkeypatch.setattr(IC, "SAM_CROP_PX", 64)
    c = ImageCanvas(); c.resize(200, 200)
    c.set_image(np.full((200, 200, 3), 30, np.uint8), None, None)
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.current_class_id = 2                     # spalling
    c._sam_add_point(30, 30, 1)                # region A -> crop (0,0,64,64)
    assert c._sam_crop == (0, 0, 64, 64)
    c._sam_add_point(150, 150, 1)             # region B (far) -> re-crop, A finalized
    assert c._sam_crop == (118, 118, 182, 182)
    assert c._sam_points == [(150, 150)]       # current region = B
    p = c._sam_preview
    assert p[15, 20] == 255                    # region A block kept (accumulated)
    assert p[133, 138] == 255                  # region B block present
    assert c.commit_sam() is True              # commit writes BOTH regions
    assert c.brush_mask_spalling[15, 20] == 255
    assert c.brush_mask_spalling[133, 138] == 255


def test_sam_undo_keeps_accumulated_regions(monkeypatch):
    """Undo removes points from the current region only; finalized regions stay."""
    import labeling_tool.core.canvas.image_canvas as IC
    monkeypatch.setattr(IC, "SAM_CROP_PX", 64)
    c = ImageCanvas(); c.resize(200, 200)
    c.set_image(np.full((200, 200, 3), 30, np.uint8), None, None)
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c._sam_add_point(30, 30, 1)               # region A finalized on next far click
    c._sam_add_point(150, 150, 1)             # region B (current)
    assert c.undo_sam_point() is True          # drop B's only point
    p = c._sam_preview
    assert p is not None and p[15, 20] == 255  # region A still present
    assert p[133, 138] == 0                     # region B removed


def test_sam_click_inside_crop_refines(monkeypatch):
    import labeling_tool.core.canvas.image_canvas as IC
    monkeypatch.setattr(IC, "SAM_CROP_PX", 64)
    c = ImageCanvas(); c.resize(200, 200)
    c.set_image(np.full((200, 200, 3), 30, np.uint8), None, None)
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c._sam_add_point(100, 100, 1)              # crop (68,68,132,132)
    c._sam_add_point(110, 110, 0)              # inside -> refine, same crop
    assert c._sam_crop == (68, 68, 132, 132)
    assert c._sam_points == [(100, 100), (110, 110)]


# ---------------------------------------------------------------- point undo / redo
class _RecordingPredictor(_FakePredictor):
    """Also remembers the pixels it was last encoded with."""
    def set_image(self, bgr):
        super().set_image(bgr)
        self.last_image = bgr.copy()


def _gradient_canvas(monkeypatch, side=200):
    import labeling_tool.core.canvas.image_canvas as IC
    monkeypatch.setattr(IC, "SAM_CROP_PX", 64)
    c = ImageCanvas(); c.resize(side, side)
    img = np.zeros((side, side, 3), np.uint8)
    img[:, :, 0] = np.arange(side, dtype=np.uint8)[None, :]      # every crop differs
    img[:, :, 1] = np.arange(side, dtype=np.uint8)[:, None]
    c.set_image(img, None, None)
    pred = _RecordingPredictor()
    c.set_sam_predictor(pred)
    c.set_sam_mode(True)
    return c, img, pred


def test_redo_puts_an_undone_point_back():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    c.mousePressEvent(_RightClick(40, 40))
    both = list(c._sam_points)
    assert not c.can_redo_sam_point()
    assert c.undo_sam_point() is True
    assert c.can_redo_sam_point()
    assert c.redo_sam_point() is True
    assert c._sam_points == both and c._sam_labels == [1, 0]
    assert c.has_sam_preview()
    assert c.redo_sam_point() is False             # nothing more to redo


def test_a_new_point_drops_the_redo_steps():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    first = list(c._sam_points)
    c.mousePressEvent(_RightClick(40, 40))
    c.undo_sam_point()
    c.mousePressEvent(_LeftClick(20, 20))
    assert not c.can_redo_sam_point()
    assert len(c._sam_points) == 2 and c._sam_points[0] == first[0]
    assert c._sam_labels == [1, 1]


def test_cancel_and_commit_drop_every_point_step():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    c.mousePressEvent(_LeftClick(16, 16))
    c.undo_sam_point()
    c.cancel_sam()
    assert not c.can_undo_sam_point() and not c.can_redo_sam_point()
    assert not c.has_sam_preview()
    c.mousePressEvent(_LeftClick(15, 15))
    assert c.commit_sam()
    assert not c.can_undo_sam_point() and not c.can_redo_sam_point()


def test_undo_steps_back_into_the_previous_region(monkeypatch):
    """Undoing the first point of region B makes region A the current region
    again, so the next click inside A refines A -- with A's pixels encoded."""
    c, img, pred = _gradient_canvas(monkeypatch)
    c._sam_add_point(30, 30, 1)                # region A, crop (0,0,64,64)
    c._sam_add_point(150, 150, 1)              # region B, A folded into the preview
    assert c.undo_sam_point() is True
    assert c._sam_points == [(30, 30)] and c._sam_crop == (0, 0, 64, 64)
    assert c._sam_preview[15, 20] == 255 and c._sam_preview[133, 138] == 0
    c._sam_add_point(40, 40, 0)                # inside A: refine A
    assert c._sam_points == [(30, 30), (40, 40)]
    assert (pred.last_image == img[0:64, 0:64]).all()   # re-encoded for A, not B
    assert c.undo_sam_point() and c.undo_sam_point()
    assert not c.can_undo_sam_point() and not c.has_sam_preview()


def test_redo_steps_forward_into_the_next_region(monkeypatch):
    c, img, pred = _gradient_canvas(monkeypatch)
    c._sam_add_point(30, 30, 1)
    c._sam_add_point(150, 150, 1)
    c.undo_sam_point()
    assert c.redo_sam_point() is True
    assert c._sam_points == [(150, 150)] and c._sam_crop == (118, 118, 182, 182)
    assert c._sam_preview[15, 20] == 255 and c._sam_preview[133, 138] == 255
    c._sam_add_point(160, 160, 0)              # refine B with B's pixels encoded
    assert (pred.last_image == img[118:182, 118:182]).all()


def test_point_steps_report_through_history_changed():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    seen = []
    c.history_changed.connect(lambda: seen.append(1))
    c.mousePressEvent(_LeftClick(15, 15))
    assert seen
    seen.clear(); c.undo_sam_point(); assert seen
    seen.clear(); c.redo_sam_point(); assert seen
    seen.clear(); c.cancel_sam(); assert seen


def test_image_switch_and_leaving_sam_drop_the_point_steps():
    c = _canvas()
    c.set_sam_predictor(_FakePredictor())
    c.set_sam_mode(True)
    c.mousePressEvent(_LeftClick(15, 15))
    c.mousePressEvent(_LeftClick(16, 16))
    c.undo_sam_point()
    c.set_image(np.full((80, 120, 3), 70, np.uint8), None, None)
    assert not c.can_undo_sam_point() and not c.can_redo_sam_point()
    c.mousePressEvent(_LeftClick(15, 15))
    c.set_sam_mode(False)
    assert not c.can_undo_sam_point() and not c.can_redo_sam_point()


def test_a_failed_encode_on_undo_is_logged_not_raised(monkeypatch):
    c, img, pred = _gradient_canvas(monkeypatch)
    c._sam_add_point(30, 30, 1)
    c._sam_add_point(150, 150, 1)              # predictor now holds B's crop

    def broken(bgr):
        raise RuntimeError("encoder down")
    pred.set_image = broken
    assert c.undo_sam_point() is True          # back into A: encode fails, no raise
    assert c._sam_points == [(30, 30)]
    assert c.can_redo_sam_point()


# ---------------------------------------------------------------- cracks
class _SizedPredictor(_FakePredictor):
    def __init__(self, crop_px):
        super().__init__()
        self.crop_px = crop_px


def _crack_canvas(side=300):
    """Crack is the current class; crack and area classes have own models."""
    c = ImageCanvas(); c.resize(side, side)
    c.set_image(np.full((side, side, 3), 90, np.uint8), None, None)
    area, crack = _SizedPredictor(1024), _SizedPredictor(512)
    c.set_sam_predictor(area, crack=crack)
    c.set_sam_mode(True)
    c.current_class_id = 1
    return c, area, crack


@pytest.fixture
def straight_trace(monkeypatch):
    """trace() replaced by a straight horizontal / vertical / diagonal line."""
    import labeling_tool.core.canvas.image_canvas as IC

    def fake(bgr, p0, p1):
        n = max(abs(p0[0] - p1[0]), abs(p0[1] - p1[1])) + 1
        if n > 200:
            raise TraceTooFar("far")
        return np.stack([np.linspace(p0[0], p1[0], n), np.linspace(p0[1], p1[1], n)],
                        1).round().astype(int)
    monkeypatch.setattr(IC, "trace", fake)


def test_crack_commit_writes_only_the_crack_layer_at_full_width():
    c, *_ = _crack_canvas()
    c.layers[2][:] = 255
    c._sam_add_point(15, 15, 1)
    assert c.commit_sam()
    assert int((c.layers[1] > 0).sum()) == 10 * 20      # the block, not thinned
    assert (c.layers[2] == 255).all()


def test_each_class_uses_its_own_predictor_and_crop():
    c, area, crack = _crack_canvas(1500)
    c._sam_add_point(700, 700, 1)
    assert c._sam_crop == (444, 444, 956, 956) and area.set_image_calls == 0
    c.leave_sam_class(2); c.current_class_id = 2
    c._sam_add_point(700, 700, 1)
    assert c._sam_crop == (188, 188, 1212, 1212)
    assert (area.set_image_calls, crack.set_image_calls) == (1, 1)


def test_leaving_the_crack_class_commits_into_crack_first():
    c, *_ = _crack_canvas()
    c._sam_add_point(15, 15, 1)
    assert c.leave_sam_class(2) is True
    assert c.layers[1].any() and not c.layers[2].any()
    assert not c.has_sam_preview() and c.current_class_id == 1


def test_leaving_an_area_class_for_crack_commits_into_the_area():
    c, *_ = _crack_canvas()
    c.current_class_id = 2
    c._sam_add_point(15, 15, 1)
    assert c.leave_sam_class(1) is True
    assert c.layers[2].any() and not c.layers[1].any()


def test_switching_between_area_classes_keeps_the_preview():
    c, *_ = _crack_canvas()
    c.current_class_id = 2
    c._sam_add_point(15, 15, 1)
    assert c.leave_sam_class(3) is False
    assert c.has_sam_preview() and not c.layers[2].any()


def test_a_commit_is_one_undo_step():
    c, *_ = _crack_canvas()
    c._sam_add_point(15, 15, 1)
    c._sam_add_point(20, 20, 1)
    c.commit_sam()
    assert c.undo() and not c.layers[1].any() and not c.can_undo()


def test_trace_draws_a_one_px_line_between_clicks(straight_trace):
    c, _, crack = _crack_canvas()
    c.set_sam_trace(True)
    for x, y in ((10, 50), (60, 50), (60, 90)):
        c._sam_add_point(x, y, 1)
    assert int((c._sam_preview > 0).sum()) == 51 + 40
    assert crack.set_image_calls == 0                   # no model involved
    assert c.commit_sam() and int((c.layers[1] > 0).sum()) == 91
    c._sam_add_point(200, 200, 1)                       # a new trace, not joined on
    assert not c.has_sam_preview()


def test_first_trace_click_has_no_preview_but_can_be_undone(straight_trace):
    c, *_ = _crack_canvas()
    c.set_sam_trace(True)
    c._sam_add_point(10, 50, 1)
    assert not c.has_sam_preview() and c.can_undo_sam_point()
    assert c._visible_sam_points() == [(10, 50, 1)]     # still drawn
    assert c.undo_sam_point() and c._visible_sam_points() == []


def test_trace_ignores_the_right_button(straight_trace):
    c, *_ = _crack_canvas()
    c.set_sam_trace(True)
    c._sam_add_point(10, 50, 0)
    assert not c.can_undo_sam_point()


def test_trace_keeps_the_point_selection_preview(straight_trace):
    c, *_ = _crack_canvas()
    c._sam_add_point(15, 15, 1)                         # block at rows 10-19
    c.set_sam_trace(True)
    c._sam_add_point(100, 100, 1); c._sam_add_point(120, 100, 1)
    assert c._sam_preview[15, 15] == 255 and c._sam_preview[100, 110] == 255
    assert c.commit_sam() and int((c.layers[1] > 0).sum()) == 200 + 21


def test_undo_and_redo_cross_the_method_boundary(straight_trace):
    c, *_ = _crack_canvas()
    c._sam_add_point(15, 15, 1)
    c.set_sam_trace(True)
    c._sam_add_point(100, 100, 1); c._sam_add_point(120, 100, 1)
    full = c._sam_preview.copy()
    c.undo_sam_point(); c.undo_sam_point()
    assert c.sam_trace and int((c._sam_preview > 0).sum()) == 200
    c.undo_sam_point()
    assert not c.sam_trace and not c.has_sam_preview()
    for _ in range(3):
        assert c.redo_sam_point()
    assert c.sam_trace and (c._sam_preview == full).all()


def test_back_to_points_starts_the_next_trace_afresh(straight_trace):
    c, *_ = _crack_canvas()
    c.set_sam_trace(True)
    c._sam_add_point(100, 100, 1); c._sam_add_point(120, 100, 1)
    c.set_sam_trace(False)
    assert int((c._sam_preview > 0).sum()) == 21
    c.set_sam_trace(True)
    c._sam_add_point(100, 200, 1)
    assert int((c._sam_preview > 0).sum()) == 21        # not joined to the old end


def test_too_far_adds_no_point_and_reports(straight_trace):
    c, *_ = _crack_canvas()
    seen = []
    c.sam_notice.connect(seen.append)
    c.set_sam_trace(True)
    c._sam_add_point(10, 10, 1)
    c._sam_add_point(290, 10, 1)
    assert seen == ["sam_trace_too_far"] and c._visible_sam_points() == [(10, 10, 1)]
    c._sam_add_point(40, 10, 1)                         # continues from the first point
    assert int((c._sam_preview > 0).sum()) == 31


def test_a_failed_predictor_reports_and_keeps_earlier_regions():
    c, _, crack = _crack_canvas(1500)
    seen = []
    c.sam_notice.connect(seen.append)
    c._sam_add_point(300, 300, 1)
    before = c._sam_preview.copy()

    def broken(bgr):
        raise RuntimeError("model file damaged")
    crack.set_image = broken
    c._sam_add_point(1300, 1300, 1)
    assert seen == ["sam_failed"] and (c._sam_preview == before).all()
    assert QApplication.overrideCursor() is None


def test_leaving_for_an_area_class_turns_tracing_off(straight_trace):
    c, *_ = _crack_canvas()
    c.set_sam_trace(True)
    c.leave_sam_class(2)
    assert not c.sam_trace


def test_a_long_trace_does_not_keep_a_full_mask_per_click(straight_trace):
    """Undo steps once held one photo-sized mask each: 78 MB per click on a
    panorama, with no limit."""
    import tracemalloc
    c, *_ = _crack_canvas(3000)                        # 9 MB per full mask
    c.set_sam_trace(True)
    c._sam_add_point(100, 100, 1); c._sam_add_point(200, 100, 1)
    tracemalloc.start()
    try:
        for i in range(12):
            c._sam_add_point(200 + 100 * (i % 2), 200 + 100 * i, 1)
        held = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
    assert held < 3 * 9_000_000, f"{held / 1e6:.0f} MB held"
    full = c._sam_preview.copy()
    for _ in range(12):
        c.undo_sam_point()
    assert int((c._sam_preview > 0).sum()) == 101      # back to the first segment
    for _ in range(12):
        c.redo_sam_point()
    assert (c._sam_preview == full).all()


def test_a_second_trace_click_on_the_same_spot_is_ignored(straight_trace):
    """A double click must not leave a one-pixel crack behind."""
    c, *_ = _crack_canvas()
    c.set_sam_trace(True)
    c._sam_add_point(50, 50, 1); c._sam_add_point(50, 50, 1)
    assert not c.has_sam_preview() and not c.commit_sam()
    c.undo_sam_point()
    assert not c.can_undo_sam_point()                  # one click, one step
