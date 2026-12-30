"""Finding the closed region a fill click lands in.

The fill tool floods the unlabelled pixels around a click and stops at every
labelled pixel, whatever its class. Pixels touch through their four sides
only, so a one-pixel diagonal line (a thin crack, a quick outline) holds the
fill. A region that reaches the photo's edge is not closed: filling it would
label everything outside the outlines the user drew.
"""

from __future__ import annotations

import cv2
import numpy as np

# closed_region's answer for a region that reaches the photo's edge
OPEN = object()


def closed_region(barrier: np.ndarray, x: int, y: int):
    """The unlabelled region around pixel (x, y) of `barrier` (uint8, non-zero
    = labelled; not changed).

    Returns None when (x, y) is outside the photo or labelled itself, OPEN
    when the region reaches the photo's edge, else (x0, y0, region): the
    region's bounding rectangle's corner and a boolean array of that
    rectangle, True inside the region. Only the rectangle is returned, so a
    small fill on a panorama stays small for the caller and the undo history.
    """
    height, width = barrier.shape[:2]
    if not (0 <= x < width and 0 <= y < height) or barrier[y, x]:
        return None
    # OpenCV's scanline fill: about 0.1 s for a whole 10000 x 4000 photo.
    # MASK_ONLY leaves `barrier` alone and marks the region with 255 in
    # `marks`, which OpenCV wants one pixel larger on every side.
    marks = np.zeros((height + 2, width + 2), np.uint8)
    flags = 4 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | (255 << 8)
    _count, _img, _marks, (x0, y0, w, h) = cv2.floodFill(
        barrier, marks, (int(x), int(y)), 0, 0, 0, flags)
    if x0 == 0 or y0 == 0 or x0 + w == width or y0 + h == height:
        return OPEN
    return x0, y0, marks[y0 + 1:y0 + 1 + h, x0 + 1:x0 + 1 + w] > 0


def labelled(layers) -> np.ndarray | None:
    """Every labelled pixel of the given 0/255 layers in one array (None
    when there is no layer)."""
    out = None
    for layer in layers:
        if layer is None:
            continue
        # cv2 is several times faster than numpy on a 40-megapixel layer
        out = layer.copy() if out is None else cv2.bitwise_or(out, layer, dst=out)
    return out
