"""Looking at a photo is not editing it: the repair areas fitted for display
must not write the AI mask into Labeling/ nor mark the photo for upload."""
import cv2
import numpy as np
import pytest
from PyQt5.QtCore import QThreadPool
from PyQt5.QtWidgets import QApplication

from labeling_tool.ui.derived_mask_worker import wait_for_derived
from labeling_tool.session import mask_store, naming
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])
_FILES = [naming.stitched_filename(n) for n in (1, 2)]


@pytest.fixture
def make_win(tmp_path):
    """Two photos, each with an AI mask (a spalling square), as fetched."""
    wins = []

    def make(synced=()):
        ws = Workspace(root=tmp_path, session_id=45)
        ws.ensure()
        manifest = Manifest(session_id=45, base="")
        mask = np.zeros((200, 200), np.uint8)
        mask[80:120, 80:120] = 2
        for num, name in enumerate(_FILES, start=1):
            cv2.imwrite(str(ws.origin_dir / name), np.zeros((200, 200, 3), np.uint8))
            cv2.imwrite(str(ws.detected_dir / naming.detected_mask_filename(num)), mask)
            manifest.add(PhotoEntry(filename=name, timestamp=num, photo_id=num,
                                    report_photo_num=num, px_per_cm=1.0,
                                    synced=name in synced))
        win = ViewerMainWindow(ws, manifest, None)
        wins.append(win)
        win.show()
        _settle()
        return win

    yield make
    for win in wins:
        win.close()


def _settle():
    """Let the background derived masks finish and reach the window."""
    for _ in range(3):
        assert QThreadPool.globalInstance().waitForDone(10_000)
        wait_for_derived()
        QApplication.processEvents()


def _labeled(win, name):
    return (win.output_dir / mask_store.mask_name(name)).exists()


def test_browsing_leaves_photos_unedited(make_win):
    win = make_win()
    assert win.canvas.bbox_interaction.boxes          # fitted and shown
    for _ in range(2):                                # first visit, then from disk
        win.go_next(); _settle()
        assert win.canvas.bbox_interaction.boxes
        win.go_prev(); _settle()
    assert [_labeled(win, f) for f in _FILES] == [False, False]
    assert [win._list_item_mark(f) for f in _FILES] == [None, None]
    assert win._pending_upload_count() == 0


def test_browsing_keeps_an_uploaded_photo_uploaded(make_win):
    win = make_win(synced=_FILES)
    win.go_next(); _settle()
    win.go_prev(); _settle()
    assert [win._list_item_mark(f) for f in _FILES] == ["uploaded", "uploaded"]


def test_saving_by_hand_accepts_the_ai_mask(make_win):
    win = make_win()
    win._on_brush_save(); _settle()
    assert _labeled(win, _FILES[0])
    assert win._list_item_mark(_FILES[0]) == "pending"


def test_repair_areas_refitted_after_a_mask_edit_are_saved(make_win):
    from labeling_tool.core.bbox.io import load_bboxes
    win = make_win()
    win.canvas.bbox_interaction.boxes = []            # nothing fitted yet
    win._on_mask_edited()
    win._on_brush_save(); _settle()
    assert win.canvas.bbox_interaction.boxes
    win.go_next(); _settle()
    assert load_bboxes(win.output_dir / mask_store.bbox_name(_FILES[0]))


def test_repair_areas_fitted_on_return_to_a_labeled_photo_are_saved(make_win):
    """A labeled photo whose JSON has no areas, as v0.2.27 and older left it
    after a quick switch: seen again, it is fitted, saved and sent again."""
    from labeling_tool.core.bbox.io import load_bboxes, save_bboxes
    win = make_win(synced=_FILES)
    win.canvas.bbox_interaction.boxes = []
    win._on_mask_edited()
    path = win.output_dir / mask_store.bbox_name(_FILES[0])
    win.go_next(); _settle()
    save_bboxes(path, _FILES[0], [], 1.0, "server")
    win._manifest.get(_FILES[0]).synced = True        # uploaded with no boxes
    win.go_prev(); _settle()
    win._save_all_artifacts(silent=True, only_if_edited=True)   # what an upload does
    assert load_bboxes(path)
    assert win._list_item_mark(_FILES[0]) == "pending"


def test_a_repair_area_drawn_right_after_a_save_is_kept(make_win):
    win = make_win()
    fitted = list(win.canvas.bbox_interaction.boxes)
    win.canvas.bbox_interaction.boxes = []
    win._on_brush_save()                       # the background fit is under way
    mine = fitted + fitted
    win.canvas.bbox_interaction.boxes = list(mine)
    win._mark_bbox_edited()
    _settle()
    assert len(win.canvas.bbox_interaction.boxes) == len(mine)
