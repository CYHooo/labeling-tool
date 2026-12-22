"""Trace a crack between two clicks: the cheapest path along dark lines.

Pure function, no model. It covers the cracks SAM selects only partly
(faint lines, glossy or rough floors); the result is a 1 px centerline,
like a brush stroke.
"""

from __future__ import annotations

import cv2
import numpy as np
# Explicit submodule imports, so PyInstaller collects them.
from skimage.filters import sato
from skimage.graph import route_through_array

MAX_SPAN_PX = 1024      # per axis; the search grows with the window's area
_MARGIN_PX = 128        # room for the crack to bend outside the two clicks
_MIN_WINDOW_PX = 512


class TraceTooFar(ValueError):
    """The two points are more than MAX_SPAN_PX apart on one axis."""


def _window(a: int, b: int, size: int) -> tuple[int, int]:
    """[start, stop) around a and b on one axis, inside [0, size)."""
    lo, hi = min(a, b) - _MARGIN_PX, max(a, b) + _MARGIN_PX + 1
    grow = max(0, _MIN_WINDOW_PX - (hi - lo))
    lo -= grow // 2
    hi += grow - grow // 2
    if lo < 0:
        lo, hi = 0, hi - lo
    if hi > size:
        lo, hi = max(0, lo - (hi - size)), size
    return lo, hi


def _dark_lines(bgr: np.ndarray) -> np.ndarray:
    """0..1 response to dark lines a few pixels wide."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    ridges = sato(gray.astype(np.float32) / 255.0, sigmas=(1.5, 2.5, 4),
                  black_ridges=True)
    return np.clip(ridges / (np.percentile(ridges, 99.5) + 1e-6), 0.0, 1.0)


def trace(bgr: np.ndarray, p0: tuple[int, int],
          p1: tuple[int, int]) -> np.ndarray:
    """(N, 2) integer (x, y) pixels from p0 to p1, 8-connected."""
    (ax, ay), (bx, by) = ((int(p[0]), int(p[1])) for p in (p0, p1))
    if max(abs(ax - bx), abs(ay - by)) > MAX_SPAN_PX:
        raise TraceTooFar(f"{(ax, ay)} -> {(bx, by)}")
    h, w = bgr.shape[:2]
    x0, x1 = _window(ax, bx, w)
    y0, y1 = _window(ay, by, h)
    cost = 1.0 / (0.03 + _dark_lines(bgr[y0:y1, x0:x1]))
    path, _ = route_through_array(cost, (ay - y0, ax - x0), (by - y0, bx - x0),
                                  fully_connected=True, geometric=True)
    return np.array(path)[:, ::-1] + (x0, y0)
