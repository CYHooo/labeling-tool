"""Pure helpers around SAM: the crop around a click and the choice between
candidate masks. The models themselves are in sam2_predictor.py."""

from __future__ import annotations

import numpy as np

SAM_CROP_PX = 1024   # native-resolution window side for large-image SAM


def crop_window(h: int, w: int, cx: int, cy: int,
                side: int = SAM_CROP_PX) -> tuple[int, int, int, int]:
    """Native-resolution square window (<= side) around (cx, cy), clamped inside
    the image. Returns (x0, y0, x1, y1). Image smaller than side -> whole image.

    Running SAM on this crop keeps full detail at the click instead of squishing
    the whole panorama to 1024 (which makes clicks select the whole image).
    """
    cw = min(int(side), int(w))
    ch = min(int(side), int(h))
    x0 = int(np.clip(int(cx) - cw // 2, 0, w - cw))
    y0 = int(np.clip(int(cy) - ch // 2, 0, h - ch))
    return x0, y0, x0 + cw, y0 + ch


SAM_MAX_AREA_FRAC = 0.85   # candidates covering more of the image are blow-ups


def select_mask(masks: np.ndarray, iou: np.ndarray,
                max_area_frac: float = SAM_MAX_AREA_FRAC) -> np.ndarray:
    """Pick the best mask, rejecting whole-image blow-ups; threshold -> 0/255.

    SAM returns 3 candidates per click; on a small/ambiguous target the
    highest-iou one is often a mask covering (almost) the whole image. Discard
    candidates whose foreground area exceeds ``max_area_frac`` of the image and
    keep the highest-iou survivor (the tightest good region). If every candidate
    is a blow-up, fall back to the smallest-area one.
    """
    cand = masks[0]                                 # (num, H, W) logits
    scores = np.asarray(iou[0]).reshape(-1)
    area_frac = np.array([float((cand[i] > 0.0).mean())
                          for i in range(cand.shape[0])])
    keep = np.where(area_frac <= max_area_frac)[0]
    if keep.size:
        best = int(keep[int(np.argmax(scores[keep]))])
    else:
        best = int(np.argmin(area_frac))            # all huge -> smallest
    logits = cand[best]
    return np.where(logits > 0.0, np.uint8(255), np.uint8(0)).astype(np.uint8)
