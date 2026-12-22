"""Tracing a crack between two clicks."""
import cv2
import numpy as np
import pytest

from labeling_tool.core.sam.crack_trace import MAX_SPAN_PX, TraceTooFar, trace


def _curve(x):
    return 400 + 90 * np.sin(x / 90)


def _photo_with_curve():
    img = np.full((800, 800, 3), 170, np.uint8)
    xs = np.arange(60, 741)
    pts = np.stack([xs, _curve(xs)], 1).round().astype(np.int32)
    cv2.polylines(img, [pts], False, (60, 60, 60), 4)
    noise = np.random.default_rng(0).integers(-5, 6, img.shape)
    return np.clip(img + noise, 0, 255).astype(np.uint8), pts


def test_follows_a_curved_dark_line():
    img, curve = _photo_with_curve()
    pts = trace(img, tuple(curve[0]), tuple(curve[-1]))
    d = np.sqrt(((pts[:, None] - curve[None]) ** 2).sum(-1)).min(1)
    assert d.max() <= 4                       # a straight line misses by > 40
    assert len(pts) >= 681                    # all the way: x = 60 .. 740


def test_ends_are_the_clicked_points_and_the_path_is_connected():
    img, curve = _photo_with_curve()
    a, b = tuple(curve[100]), tuple(curve[400])
    pts = trace(img, a, b)
    assert tuple(pts[0]) == a and tuple(pts[-1]) == b
    assert np.issubdtype(pts.dtype, np.integer)
    assert np.abs(np.diff(pts, axis=0)).max() == 1


def test_same_point_twice_gives_one_point():
    img, _ = _photo_with_curve()
    assert trace(img, (200, 200), (200, 200)).tolist() == [[200, 200]]


def test_points_on_the_photo_border_stay_inside():
    img = np.full((200, 300, 3), 128, np.uint8)
    pts = trace(img, (0, 0), (299, 199))
    assert tuple(pts[0]) == (0, 0) and tuple(pts[-1]) == (299, 199)
    assert pts.min() >= 0 and pts[:, 0].max() <= 299 and pts[:, 1].max() <= 199


def test_too_far_raises():
    img = np.full((40, 1100, 3), 128, np.uint8)
    assert MAX_SPAN_PX == 1024
    assert len(trace(img, (0, 20), (1024, 20))) >= 1025
    with pytest.raises(TraceTooFar):
        trace(img, (0, 20), (1025, 20))


def test_a_flat_image_still_gives_a_path():
    img = np.full((600, 600, 3), 128, np.uint8)
    pts = trace(img, (100, 100), (300, 100))
    assert tuple(pts[-1]) == (300, 100) and np.isfinite(pts).all()
