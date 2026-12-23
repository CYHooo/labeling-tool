"""The highlight and 15 cm files are written by the save on the UI thread and
by the background job of the same photo, and read by the upload: a reader must
never meet half a file (seen once in the suite on an M-series Mac)."""
import os
import threading
import time

import cv2
import numpy as np
import pytest

from labeling_tool.core import derived_masks as dm


def _layers(shift=0):
    mask = (np.random.default_rng(0).random((700, 700)) > 0.9995).astype(np.uint8)
    return {1: np.roll(mask, shift, 0)}


def _read(path):
    return cv2.imdecode(np.frombuffer(dm.read_file(path), np.uint8), cv2.IMREAD_UNCHANGED)


def test_a_reader_never_meets_half_a_file(tmp_path):
    hi, r15 = tmp_path / "h.png", tmp_path / "r.png"
    dm.generate_derived_layers(_layers(), 1.0, hi, r15)
    stop = threading.Event()

    def write(shift):
        while not stop.is_set():
            dm.generate_derived_layers(_layers(shift), 1.0, hi, r15)

    writers = [threading.Thread(target=write, args=(s,)) for s in (0, 300)]
    for w in writers:
        w.start()
    try:
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            assert _read(hi) is not None and _read(r15) is not None
    finally:
        stop.set()
        for w in writers:
            w.join()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["h.png", "r.png"]


def test_a_file_held_open_is_still_written(tmp_path, monkeypatch):
    """Windows refuses to replace a file another thread has open."""
    monkeypatch.setattr(dm, "_REPLACE_WAIT_S", 0)

    def refused(*a):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(os, "replace", refused)
    hi = tmp_path / "h.png"
    dm.generate_derived_layers(_layers(), 0, hi, None)
    assert np.array_equal(_read(hi), dm.build_highlight_layers(_layers()))
    assert [p.name for p in tmp_path.iterdir()] == ["h.png"]


def test_a_refused_replace_is_tried_again(tmp_path, monkeypatch):
    monkeypatch.setattr(dm, "_REPLACE_WAIT_S", 0)
    real, calls = os.replace, []

    def busy_once(a, b):
        calls.append(b)
        if len(calls) == 1:
            raise PermissionError(13, "in use")
        real(a, b)

    monkeypatch.setattr(os, "replace", busy_once)
    dm.generate_derived_layers(_layers(), 0, tmp_path / "h.png", None)
    assert len(calls) == 2 and _read(tmp_path / "h.png") is not None


def test_a_file_being_replaced_is_read_again(tmp_path, monkeypatch):
    """Windows refuses to open a file in the moment it is replaced; an upload
    must not fail over that."""
    monkeypatch.setattr(dm, "_REPLACE_WAIT_S", 0)
    path = tmp_path / "h.png"
    path.write_bytes(b"new")
    real, refusals = type(path).read_bytes, [1, 1]

    def busy(self):
        if refusals:
            refusals.pop()
            raise PermissionError(13, "in use")
        return real(self)
    monkeypatch.setattr(type(path), "read_bytes", busy)
    assert dm.read_file(path) == b"new"
    refusals.extend([1] * 99)
    with pytest.raises(PermissionError):
        dm.read_file(path)


def test_a_missing_folder_does_not_raise(tmp_path):
    hi, _ = dm.generate_derived_layers(_layers(), 0, tmp_path / "gone" / "h.png", None)
    assert hi.any()
