"""Measure crack labeling on photos with known cracks, using the app's own
SAM predictor.

    python -m tools.eval_crack_sam <folder> [--gpu]

The folder holds eval.json (a list of {name, split, kind, pts}) and, per
item, <name>.png (a 1024 x 1024 photo tile) and <name>.npz (bit-packed masks:
"gt" = every crack, "seg" = the centerline to recover). pts are the clicks
[end, end, middle]. Only split "test" / kind "miss" is used: cracks the
server's detector missed.

A result counts as a success when its centerline covers at least 80 % of the
wanted one and at least 80 % of it lies on a real crack (8 px tolerance).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import cv2
import numpy as np
from skimage.morphology import skeletonize

from labeling_tool.core.sam.predictor import crop_window
from labeling_tool.core.sam.sam2_predictor import LazySam2Predictor

_TOLERANCE_PX = 8
_NEAR = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * _TOLERANCE_PX + 1,) * 2)
# Lowest acceptable success rates (docs/superpowers/specs/2026-12-22-...).
REQUIRED = {"1 click": 0.60, "3 clicks": 0.75}
_predictor = None
_THREADS_PER_JOB = 4     # the default, one per core, chokes parallel jobs


def _success(line: np.ndarray, wanted: np.ndarray, cracks: np.ndarray) -> bool:
    if not line.any():
        return False
    near = [cv2.dilate(m.astype(np.uint8), _NEAR) > 0 for m in (line, cracks)]
    return bool(near[0][wanted].mean() >= 0.8 and near[1][line].mean() >= 0.8)


class _Card:
    """The graphics card without a way back: a failure stops the run."""
    def __init__(self):
        from labeling_tool.core.sam import gpu
        self._encoder = gpu.open_encoder("crack", gpu.devices()[0])

    def encoder(self, _kind):
        return self._encoder

    def running(self):
        return contextlib.nullcontext()

    def fail(self, exc):
        raise exc


def evaluate(folder: Path, on_gpu: bool, item: dict) -> dict[str, bool]:
    global _predictor
    if _predictor is None:
        _predictor = LazySam2Predictor("crack", threads=_THREADS_PER_JOB,
                                       engine=_Card() if on_gpu else None)
        cv2.setNumThreads(1)
    photo = cv2.imread(str(folder / f"{item['name']}.png"))
    h, w = photo.shape[:2]
    packed = np.load(folder / f"{item['name']}.npz")
    cracks, wanted = (np.unpackbits(packed[k])[:h * w].reshape(h, w) > 0
                      for k in ("gt", "seg"))
    end0, end1, middle = (tuple(p) for p in item["pts"])
    x0, y0, x1, y1 = crop_window(h, w, *middle, _predictor.crop_px)
    window = np.s_[y0:y1, x0:x1]
    result = {}
    _predictor.set_image(photo[window])
    for name, clicks in (("1 click", [middle]), ("3 clicks", [middle, end0, end1])):
        local = [(min(max(x - x0, 0), x1 - x0 - 1), min(max(y - y0, 0), y1 - y0 - 1))
                 for x, y in clicks]
        mask = _predictor.predict(local, [1] * len(local)) > 0
        result[name] = _success(skeletonize(mask), wanted[window], cracks[window])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // (2 * _THREADS_PER_JOB)))
    parser.add_argument("--gpu", action="store_true", help="encode on the graphics card")
    args = parser.parse_args()
    items = [i for i in json.loads((args.folder / "eval.json").read_text())
             if i["split"] == "test" and i["kind"] == "miss"]
    with ProcessPoolExecutor(args.jobs) as pool:
        results = list(pool.map(partial(evaluate, args.folder, args.gpu), items))
    ok = True
    for name, required in REQUIRED.items():
        rate = float(np.mean([r[name] for r in results]))
        ok &= rate >= required
        print(f"{name:9s} {rate:.3f}  (required {required:.2f})  n={len(results)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
