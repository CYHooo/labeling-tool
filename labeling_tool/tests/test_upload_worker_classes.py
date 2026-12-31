import cv2
import numpy as np
from PyQt5.QtWidgets import QApplication

from labeling_tool.core.classes import ClassRegistry, LabelClass
from labeling_tool.session import mask_store
from labeling_tool.ui import upload_worker as UW

_app = QApplication.instance() or QApplication([])


def _prepare(tmp_path, label):
    ldir = tmp_path / "Labeling"; ldir.mkdir()
    (tmp_path / "HighLight").mkdir(); (tmp_path / "Repair15").mkdir()
    name = mask_store.mask_name("stitched_1.jpg")
    for d in ("Labeling", "HighLight", "Repair15"):
        cv2.imwrite(str(tmp_path / d / name), label)
    return ldir


class _Client:
    def __init__(self, listing=None):
        self.listing = listing

    def list_classes(self):
        if self.listing is None:
            raise UW.requests.ConnectionError("down")
        return self.listing


def test_known_classes_get_areas_and_unknown_ones_are_reported(tmp_path):
    label = np.zeros((20, 20), np.uint8)
    label[0:2, 0:2] = 3          # known after sync
    label[5:6, 5:6] = 9          # nobody on the server knows 9
    ldir = _prepare(tmp_path, label)
    listing = ClassRegistry([LabelClass(3, "백태", "area", "#3C8CFF")]).to_payload()
    worker = UW.UploadWorker(
        _Client(listing), session_id=45,
        specs=[{"filename": "stitched_1.jpg", "timestamp": 1, "px_per_cm": 10.0}],
        labeling_dir=str(ldir), edit_batch_id="b", class_registry=ClassRegistry())
    items, _cache = worker._build_items()
    assert items[0]["classAreas"] == [{"classId": 3, "areaMm2": 4.0, "pixelCount": 4}]
    assert worker.unknown_classes == [9]


class _NoV5Client:
    """A server without the class API (V5): list_classes answers 404."""

    def list_classes(self):
        from labeling_tool.api.errors import ViewerApiError
        raise ViewerApiError("NOT_FOUND", "no class API", 404)


def test_server_without_class_api_uploads_builtins_only(tmp_path):
    label = np.zeros((20, 20), np.uint8)
    label[0:2, 0:2] = 3          # known only to the stale local registry
    ldir = _prepare(tmp_path, label)
    passed = ClassRegistry([LabelClass(3, "백태", "area", "#3C8CFF")])
    worker = UW.UploadWorker(
        _NoV5Client(), session_id=45,
        specs=[{"filename": "stitched_1.jpg", "timestamp": 1, "px_per_cm": 10.0}],
        labeling_dir=str(ldir), edit_batch_id="b", class_registry=passed)
    items, _cache = worker._build_items()
    assert "classAreas" not in items[0]
    assert worker.unknown_classes == [3]


def test_a_retired_class_still_sends_its_area(tmp_path):
    # registering replaces a photo's classAreas as a whole: leaving a
    # retired class out would delete its area on the server
    label = np.zeros((20, 20), np.uint8)
    label[0:2, 0:2] = 3
    label[4:7, 4:7] = 7          # retired on the server
    ldir = _prepare(tmp_path, label)
    listing = {"classes": [{"classId": 3, "name": "백태"}],
               "retired": [{"classId": 7, "name": "들뜸"}], "canAdd": False}
    worker = UW.UploadWorker(
        _Client(listing), session_id=45,
        specs=[{"filename": "stitched_1.jpg", "timestamp": 1, "px_per_cm": 10.0}],
        labeling_dir=str(ldir), edit_batch_id="b", class_registry=ClassRegistry())
    items, cache = worker._build_items()
    assert items[0]["classAreas"] == [
        {"classId": 3, "areaMm2": 4.0, "pixelCount": 4},
        {"classId": 7, "areaMm2": 9.0, "pixelCount": 9}]
    assert worker.unknown_classes == []
    sent = cv2.imdecode(np.frombuffer(cache[1]["mask"], np.uint8), cv2.IMREAD_UNCHANGED)
    assert (sent == label).all(), "the mask goes as it is on disk"


def test_offline_class_list_keeps_the_windows_registry(tmp_path):
    label = np.zeros((20, 20), np.uint8)
    label[0:2, 0:2] = 3
    ldir = _prepare(tmp_path, label)
    passed = ClassRegistry([LabelClass(3, "백태", "area", "#3C8CFF")])
    worker = UW.UploadWorker(
        _Client(None), session_id=45,           # list_classes: connection error
        specs=[{"filename": "stitched_1.jpg", "timestamp": 1, "px_per_cm": 10.0}],
        labeling_dir=str(ldir), edit_batch_id="b", class_registry=passed)
    items, _cache = worker._build_items()
    assert [a["classId"] for a in items[0]["classAreas"]] == [3]
