"""Write labeling_tool/models/sam/gpu_check.npz: a drawn picture and the
selection each model must return for it (core/sam/gpu.py compares a graphics
card's with it). Computed by the GPU encoders' own files, on the CPU.

    python -m tools.make_gpu_check
"""
import cv2
import numpy as np
import onnxruntime as ort

from labeling_tool.core.sam import gpu, sam2_predictor


def picture() -> np.ndarray:
    """A wall with a crack and a darker patch under the click."""
    rng = np.random.default_rng(0)
    img = np.full((512, 512, 3), 150, np.uint8)
    cv2.ellipse(img, (256, 250), (120, 80), 0, 0, 360, (112, 118, 124), -1)
    line = np.array([[30, 240], [140, 275], [256, 250], [380, 285], [480, 262]], np.int32)
    cv2.polylines(img, [line], False, (38, 38, 38), 6)
    return cv2.GaussianBlur(img + rng.integers(0, 25, img.shape, np.uint8), (3, 3), 0)


def main() -> None:
    img, point = picture(), (256, 250)
    out = {"picture": img, "point": np.array(point)}
    for kind in gpu.KINDS:
        encoder = ort.InferenceSession(str(gpu.encoder_path(kind)),
                                       providers=["CPUExecutionProvider"])
        predictor = sam2_predictor.load(kind)
        predictor.set_image(img, encoder)
        mask = predictor.predict([point], [1]) > 0
        predictor.set_image(img)
        other = predictor.predict([point], [1]) > 0
        print(kind, "selected", int(mask.sum()), "px; INT8 agrees",
              f"{(mask & other).sum() / (mask | other).sum():.3f}")
        out[kind] = np.packbits(mask)
    np.savez_compressed(gpu.encoder_path("crack").with_name("gpu_check.npz"), **out)


if __name__ == "__main__":
    main()
