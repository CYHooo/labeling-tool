"""Local SAM2.1 small inference via onnxruntime (no torch). The encoder can
run on the graphics card (gpu.py); everything else is CPU work.

Two models share one interface: "crack" is fine-tuned to select the crack
line under a click, "generic" is the stock model for every area class. The
pre- and post-processing must match how the crack model was trained; see
docs/superpowers/specs/2026-12-22-crack-sam-integration-design.md, 5.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from labeling_tool.core.app_paths import bundled_path
from labeling_tool.core.sam.predictor import select_mask

_MEAN = np.array([123.675, 116.28, 103.53], np.float32)
_STD = np.array([58.395, 57.12, 57.375], np.float32)
_INPUT = 1024                                   # encoder input side

# Native-resolution window around the first click, per model. The crack
# model was trained on 512 px windows: in a larger one a 6 px crack covers
# only about 1.5 cells of the 256 x 256 mask.
CROP_PX = {"crack": 512, "generic": 1024}


def model_paths(kind: str) -> tuple[Path, Path]:
    """(encoder, decoder) ONNX paths of the "crack" or "generic" model."""
    base = bundled_path("models", "sam")
    return (base / f"sam2.1_small_{kind}_encoder.int8.onnx",
            base / f"sam2.1_small_{kind}_decoder.onnx")


def models_available() -> bool:
    return all(p.exists() for kind in CROP_PX for p in model_paths(kind))


class Sam2OnnxPredictor:
    def __init__(self, encoder, decoder, crop_px: int):
        self._enc = encoder
        self._dec = decoder
        self.crop_px = crop_px
        self._features: dict | None = None
        self._hw = (0, 0)

    def set_image(self, bgr: np.ndarray, encoder=None) -> None:
        """Encode a crop: scale its long side to 1024, pad right / bottom.
        `encoder` replaces the CPU encoder for this one call."""
        h, w = bgr.shape[:2]
        scale = _INPUT / max(h, w)
        nh, nw = round(h * scale), round(w * scale)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
        x = np.zeros((_INPUT, _INPUT, 3), np.float32)
        x[:nh, :nw] = (resized.astype(np.float32) - _MEAN) / _STD
        self._features = None                   # a failed run leaves none behind
        emb, hr0, hr1 = (self._enc if encoder is None else encoder).run(
            None, {"images": np.ascontiguousarray(x.transpose(2, 0, 1)[None])})
        if encoder is not None and not np.isfinite(emb).all():
            raise RuntimeError("the encoder returned invalid numbers")
        self._features = {"image_embeddings": emb, "high_res_feats_0": hr0,
                          "high_res_feats_1": hr1}
        self._hw = (h, w)

    def predict(self, points_xy, labels) -> np.ndarray:
        """0/255 mask of the crop's size for clicks in crop pixels
        (label 1 = include, 0 = exclude)."""
        if self._features is None:
            raise RuntimeError("call set_image() before predict()")
        h, w = self._hw
        side = max(h, w)
        # No (0, 0, -1) padding point: the exported decoder adds its own.
        coords = np.array(points_xy, np.float32).reshape(1, -1, 2) * (_INPUT / side)
        low_res, iou = self._dec.run(None, {
            **self._features,
            "point_coords": coords.astype(np.float32),
            "point_labels": np.array(labels, np.int32).reshape(1, -1),
        })
        masks = np.stack([
            cv2.resize(m, (side, side), interpolation=cv2.INTER_LINEAR)[:h, :w]
            for m in low_res[0]])
        return select_mask(masks[None], iou)


def load(kind: str, threads: int = 0) -> Sam2OnnxPredictor:
    """Open a model; `threads` = 0 lets onnxruntime use every core."""
    import onnxruntime as ort                   # lazy: only once SAM is used

    options = ort.SessionOptions()
    # The arena keeps ~1.6 GB per model after the first run; without it a
    # model needs ~0.5 GB and runs just as fast.
    options.enable_cpu_mem_arena = False
    options.intra_op_num_threads = threads
    encoder, decoder = (
        ort.InferenceSession(str(p), options, providers=["CPUExecutionProvider"])
        for p in model_paths(kind))
    return Sam2OnnxPredictor(encoder, decoder, CROP_PX[kind])


class LazySam2Predictor:
    """Opens its model on the first set_image(), so a window opens without
    waiting for models that may never be used. With an `engine` (gpu.py) it
    encodes on the graphics card while that works, else on the CPU."""

    def __init__(self, kind: str, threads: int = 0, engine=None):
        self._kind = kind
        self._threads = threads
        self._engine = engine
        self.crop_px = CROP_PX[kind]
        self._predictor: Sam2OnnxPredictor | None = None

    def set_image(self, bgr: np.ndarray) -> None:
        if self._predictor is None:
            self._predictor = load(self._kind, self._threads)
        encoder = self._engine.encoder(self._kind) if self._engine is not None else None
        if encoder is not None:
            try:
                with self._engine.running():
                    self._predictor.set_image(bgr, encoder)
                return
            except Exception as exc:  # noqa: BLE001 - this click goes on, on the CPU
                self._engine.fail(exc)
        self._predictor.set_image(bgr)

    def predict(self, points_xy, labels) -> np.ndarray:
        if self._predictor is None:
            raise RuntimeError("call set_image() before predict()")
        return self._predictor.predict(points_xy, labels)
