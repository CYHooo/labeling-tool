"""Repair areas follow the mask they were fitted to: an upload must never send
the count of an older mask, wherever the user went after drawing."""
import cv2
import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from labeling_tool.core.bbox import load_bboxes
from labeling_tool.session import mask_store, naming
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.derived_mask_worker import wait_for_derived
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])
A, B = (naming.stitched_filename(n) for n in (1, 2))


@pytest.fixture
def win(tmp_path):
    """Two photos whose AI mask has one spalling square (one repair area)."""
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
    w = ViewerMainWindow(ws, manifest, None)
    w.show()
    _settle()
    yield w
    w.close()


def _settle():
    for _ in range(3):
        wait_for_derived()
        QApplication.processEvents()


def _draw(win, on=True, area=np.s_[300:320, 300:320]):
    """Change the spalling layer the way a stroke does."""
    win.canvas.layers[2][area] = 255 if on else 0
    win._on_mask_edited()


def _saved(win, name=A):
    return len(load_bboxes(win.output_dir / mask_store.bbox_name(name)))


def test_leaving_at_once_saves_the_areas_of_the_new_mask(win):
    _draw(win)                       # a second, separate damage; no S
    win.go_next()
    _settle()
    assert _saved(win) == 2
    win.go_prev(); _settle()
    assert len(win.canvas.bbox_interaction.boxes) == 2


def test_coming_back_before_the_areas_are_ready(win):
    _draw(win)
    win.go_next(); win.go_prev()     # nothing processed in between
    _settle()
    assert len(win.canvas.bbox_interaction.boxes) == 2 and _saved(win) == 2


def test_closing_at_once_saves_them_too(win):
    _draw(win)
    win.close()
    assert _saved(win) == 2


def test_closing_from_the_next_photo_does_as_well(win):
    _draw(win)
    win.go_next()
    win.close()
    assert _saved(win) == 2


def test_an_upload_reads_the_new_areas(win, monkeypatch):
    from labeling_tool.ui import main_window as mw
    seen = []

    class Worker:
        def __init__(self, *a, specs, **k):
            seen.extend((s["filename"], _saved(win, s["filename"])) for s in specs)
            raise RuntimeError("far enough")

    monkeypatch.setattr(mw, "UploadWorker", Worker)
    win._client = object()
    _draw(win)
    win.go_next()
    _draw(win)                       # and the photo on screen
    with pytest.raises(RuntimeError, match="far enough"):
        win._on_upload()
    win._client = None
    assert seen == [(A, 2), (B, 2)]


def test_erasing_everything_leaves_no_area(win):
    _draw(win, on=False, area=np.s_[:, :])
    win._on_brush_save()
    _settle()
    assert win.canvas.bbox_interaction.boxes == [] and _saved(win) == 0


@pytest.mark.parametrize("leave", [False, True])
def test_areas_changed_by_hand_after_drawing_are_kept(win, leave):
    _draw(win)
    win.canvas.bbox_interaction.boxes = win.canvas.bbox_interaction.boxes * 3
    win._on_bbox_edited()
    if leave:
        win.go_next()
    else:
        win._on_brush_save()
    _settle()
    assert _saved(win) == 3


def test_areas_changed_by_hand_while_the_fit_runs_are_kept(win):
    _draw(win)
    win._on_brush_save()             # the fit is on its way
    win.canvas.bbox_interaction.boxes = win.canvas.bbox_interaction.boxes * 3
    win._on_bbox_edited()
    _settle()
    win._on_brush_save(); _settle()
    assert _saved(win) == 3


def test_drawing_after_that_fits_again(win):
    win.canvas.bbox_interaction.boxes = win.canvas.bbox_interaction.boxes * 3
    win._on_bbox_edited()
    _draw(win)
    win._on_brush_save(); _settle()
    assert _saved(win) == 2


def test_two_quick_saves_end_with_the_second_mask(win):
    _draw(win)
    win._on_brush_save()
    _draw(win, area=np.s_[200:220, 100:120])
    win._on_brush_save()
    _settle()
    assert _saved(win) == 3


def test_going_back_to_the_ai_result_fits_the_areas_of_the_ai_mask(win):
    # it is an edit like a stroke: saved on leaving, areas fitted to it
    _draw(win)
    win._on_brush_save(); _settle()
    assert _saved(win) == 2
    win._on_ai_reset()
    win.go_next(); _settle()
    assert _saved(win) == 1
    win.go_prev(); _settle()
    assert len(win.canvas.bbox_interaction.boxes) == 1
