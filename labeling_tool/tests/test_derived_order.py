"""Highlight and 15 cm images are made in the background. An upload must send
the ones of the mask it sends, and an older job must never win over a newer
one (2026-12-22: drawing and uploading without saving first sent old ones)."""
import threading
import time

import cv2
import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from labeling_tool.core import derived_masks
from labeling_tool.tests.test_side_panel import _make_window
from labeling_tool.ui import derived_mask_worker as dmw

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def win(tmp_path, monkeypatch):
    w = _make_window(tmp_path, monkeypatch)
    dmw.wait_for_derived()
    w.current_scale = _SCALE
    yield w
    dmw.wait_for_derived()
    monkeypatch.setattr(w, "_ask_close_unuploaded", lambda n: "close")
    w.close()


def _slow_first(monkeypatch, delay=0.4):
    """The first background job takes `delay`; later ones run at full speed."""
    real, calls = derived_masks.generate_derived_layers, []

    def slow(*args):
        calls.append(1)
        if len(calls) == 1:
            time.sleep(delay)
        return real(*args)
    monkeypatch.setattr(dmw, "generate_derived_layers", slow)


def _layers(row):
    crack = np.zeros((8, 8), np.uint8)
    crack[row] = 255
    return {1: crack, 2: np.zeros((8, 8), np.uint8)}


# The 15 cm image at this scale reaches 2 px from the crack, so on the 8 px
# photos it tells the rows apart (a highlight always covers all of them).
_SCALE = 0.1


def _on_disk(win):
    path = win.repair15_dir / win._save_mask_path(win.image_files[0]).name
    return cv2.imread(str(path), cv2.IMREAD_UNCHANGED) > 0


def _expected(row):
    return derived_masks.build_repair15_layers(_layers(row), _SCALE) > 0


def test_the_expected_images_differ():
    assert (_expected(0) != _expected(7)).any()


def test_the_newer_job_wins(win, monkeypatch):
    _slow_first(monkeypatch)
    name = win.image_files[0]
    win._dispatch_derived(name, _layers(0), _SCALE)
    win._dispatch_derived(name, _layers(7), _SCALE)
    dmw.wait_for_derived()
    assert (_on_disk(win) == _expected(7)).all()


def test_a_save_on_closing_is_not_overwritten_by_an_older_job(win, monkeypatch):
    _slow_first(monkeypatch)
    name = win.image_files[0]
    win._dispatch_derived(name, _layers(0), _SCALE)
    win.canvas.layers[1][:] = _layers(7)[1]
    win._edited[name] = True
    assert win._save_all_artifacts(silent=True, async_derived=False)
    dmw.wait_for_derived()
    assert (_on_disk(win) == _expected(7)).all()


def test_an_upload_waits_for_the_images_of_the_mask_it_sends(win, monkeypatch):
    from labeling_tool.ui.upload_worker import UploadWorker
    name = win.image_files[0]
    win.canvas.layers[1][:] = _layers(0)[1]
    win._edited[name] = True
    win._save_all_artifacts(silent=True)                 # saved a while ago
    dmw.wait_for_derived()
    _slow_first(monkeypatch)
    win.canvas.layers[1][:] = _layers(7)[1]
    win._edited[name] = True
    win._save_all_artifacts(silent=True, only_if_edited=True)      # as _on_upload does
    worker = UploadWorker(None, session_id=45, labeling_dir=str(win.output_dir),
                          edit_batch_id="b", specs=[
        {"filename": name, "timestamp": 1, "px_per_cm": 2.0, "scale_source": "aruco"}])
    _, cache = worker._build_items()
    sent = {k: cv2.imdecode(np.frombuffer(v, np.uint8), cv2.IMREAD_UNCHANGED)
            for k, v in cache[1].items()}
    assert (sent["mask"][7] == 1).all() and not sent["mask"][0].any()
    assert ((sent["repair15"] > 0) == _expected(7)).all()


def test_waiting_does_not_need_the_ui_thread(win, monkeypatch):
    """The upload waits on its own thread while the window stays usable."""
    _slow_first(monkeypatch)
    win._dispatch_derived(win.image_files[0], _layers(0), _SCALE)
    done = threading.Event()
    threading.Thread(target=lambda: (dmw.wait_for_derived(), done.set()), daemon=True).start()
    assert not done.wait(0.05)
    assert done.wait(5)
