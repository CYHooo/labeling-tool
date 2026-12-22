"""Does this onnxruntime start here, compute correctly, and see a GPU?

    python tools/probe_gpu_runtime.py [qt-first|ort-first]

Prints what it finds; exits 1 when the CPU part, which every user needs,
does not work. Uses the crack model on a drawn picture.
"""
import faulthandler
import platform
import sys
import time
from pathlib import Path

faulthandler.enable()
order = sys.argv[1] if len(sys.argv) > 1 else "ort-first"
if order == "qt-first":                 # PyQt5 ships its own, older VC runtime
    from PyQt5 import QtWidgets  # noqa: F401
import numpy as np
import onnxruntime as ort

if order == "ort-first":
    from PyQt5 import QtWidgets  # noqa: F401
import cv2

print(order, platform.platform(), "onnxruntime", ort.__version__, "numpy", np.__version__, flush=True)
MODELS = Path(__file__).resolve().parent.parent / "labeling_tool" / "models" / "sam"
ENCODER = str(MODELS / "sam2.1_small_crack_encoder.int8.onnx")
DECODER = str(MODELS / "sam2.1_small_crack_decoder.onnx")

picture = np.full((1024, 1024, 3), 150, np.uint8)
picture += np.random.default_rng(0).integers(0, 25, picture.shape, np.uint8)
line = np.array([[80, 500], [300, 540], [512, 505], [760, 560], [950, 520]], np.int32)
cv2.polylines(picture, [line], False, (35, 35, 35), 10)
wanted = np.zeros((1024, 1024), np.uint8)
cv2.polylines(wanted, [line], False, 1, 10)
x = (picture[..., ::-1].astype(np.float32) - [123.675, 116.28, 103.53]) / [58.395, 57.12, 57.375]
x = np.ascontiguousarray(x.transpose(2, 0, 1)[None], np.float32)

cpu = ["CPUExecutionProvider"]
encoder = ort.InferenceSession(ENCODER, providers=cpu)
start = time.perf_counter()
features = dict(zip(("image_embeddings", "high_res_feats_0", "high_res_feats_1"),
                    encoder.run(None, {"images": x})))
print(f"CPU encoder {time.perf_counter() - start:.2f}s", flush=True)
inputs = {**features, "point_coords": np.array([[[512, 505]]], np.float32),
          "point_labels": np.array([[1]], np.int32)}


def mask(session):
    low = session.run(None, inputs)[0][0, 0]
    return cv2.resize(low, (1024, 1024)) > 0


def iou(a, b):
    return (a & b).sum() / max(1, (a | b).sum())


on_cpu = mask(ort.InferenceSession(DECODER, providers=cpu))
score = iou(on_cpu, wanted > 0)
print(f"CPU mask against the drawn crack: IoU {score:.3f}", flush=True)
ok = score > 0.5

try:
    import onnxruntime_ep_webgpu as webgpu
    ort.register_execution_provider_library("webgpu", webgpu.get_library_path())
    for d in ort.get_ep_devices():
        print("device", d.ep_name, d.device.type, d.device.vendor, hex(d.device.device_id),
              dict(d.device.metadata), flush=True)
    gpus = [d for d in ort.get_ep_devices()
            if d.ep_name != "CPUExecutionProvider" and d.device.type == ort.OrtHardwareDeviceType.GPU]
    if gpus:
        options = ort.SessionOptions()
        options.add_provider_for_devices(gpus[:1], {})
        session = ort.InferenceSession(DECODER, options)
        mask(session)
        start = time.perf_counter()
        on_gpu = mask(session)
        print(f"GPU decoder {time.perf_counter() - start:.3f}s, IoU with CPU {iou(on_gpu, on_cpu):.3f}")
    else:
        print("no GPU device")
except Exception as error:
    print("GPU part unavailable:", type(error).__name__, str(error)[:500])
sys.stdout.flush()
print("CPU part", "OK" if ok else "WRONG")
sys.exit(0 if ok else 1)
