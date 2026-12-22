"""The brush keeps the width it paints with, for cracks as for areas."""
import numpy as np
import pytest

from labeling_tool.tests.test_canvas_classes import _canvas, _stroke


@pytest.mark.parametrize("cid", [1, 2])
def test_a_stroke_keeps_its_painted_width(cid):
    c = _canvas()
    c.brush_mode, c.current_class_id, c.brush_size = True, cid, 5
    _stroke(c, 20, 50, 80, 50)
    across = int((c.layers[cid][:, 50] > 0).sum())
    assert 9 <= across <= 12                     # 2 x the brush size, not 1
    assert c.undo() and not c.layers[cid].any()


def test_a_stroke_beside_an_existing_crack_leaves_it_alone():
    old = np.zeros((100, 100), np.uint8)
    old[10:14, 5:95] = 255
    c = _canvas({1: old.copy()})
    c.brush_mode, c.current_class_id, c.brush_size = True, 1, 3
    _stroke(c, 20, 60, 80, 60)
    assert (c.layers[1][:20] == old[:20]).all()
