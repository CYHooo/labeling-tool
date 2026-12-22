"""The SAM encoder on the graphics card, through onnxruntime's WebGPU plugin
(DirectX 12 on Windows, Vulkan on Linux, Metal on macOS).

The app always starts on the CPU. In the background a card has to prove
itself: a separate process (`--gpu-check`, so that a driver crash cannot take
the labeling window along) encodes a known picture and compares speed and
result with the CPU's. A software "card" for example runs, takes seconds and
returns nonsense without any error. Only then the window's own encoders are
opened, checked once more, and used from the next encode on. Anything that
goes wrong later puts SAM back on the CPU for the rest of the run.

See docs/superpowers/specs/2026-12-22-gpu-sam-design.md.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

from labeling_tool.core import app_paths
from labeling_tool.logging_setup import vlog

DEVICE_ENV = "LT_SAM_DEVICE"        # "cpu" keeps SAM off the graphics card
CHECK_ARG = "--gpu-check"
CHECK_SECONDS = 60
MIN_IOU = 0.95                      # with the stored full-precision result
MAX_TIME_RATIO = 0.7                # of the CPU's encode time, to be worth it
RESULT_DAYS = 7                     # then a card is tried again
KINDS = ("crack", "generic")
STATE_NAME = "gpu-state.json"
RUNNING_NAME = "gpu-running"

CPU, CHECKING, GPU = "cpu", "checking", "gpu"


class GpuUnavailable(Exception):
    """No card that can be used; the message says why."""


# ---------------------------------------------------------------- the card
def encoder_path(kind: str) -> Path:
    return app_paths.bundled_path("models", "sam", f"sam2.1_small_{kind}_encoder.gpu.onnx")


_registered = False


def devices() -> list:
    """The graphics cards onnxruntime can use, dedicated ones first."""
    global _registered
    import onnxruntime as ort
    import onnxruntime_ep_webgpu as webgpu
    if not _registered:
        ort.register_execution_provider_library("webgpu", webgpu.get_library_path())
        _registered = True
    names = set(webgpu.get_ep_names())
    found = {}
    for d in ort.get_ep_devices():
        if d.ep_name in names and d.device.type == ort.OrtHardwareDeviceType.GPU:
            found.setdefault(_device_id(d), d)      # several equal cards: one
    return sorted(found.values(),
                  key=lambda d: dict(d.device.metadata).get("Discrete") != "1")


def _device_id(device) -> tuple[int, int]:
    return int(device.device.vendor_id), int(device.device.device_id)


def _device_name(device) -> str:
    meta = dict(device.device.metadata)
    vendor = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel", 0x106B: "Apple"}.get(
        int(device.device.vendor_id), device.device.vendor or "")
    return meta.get("Description") or vendor or "GPU"


def open_encoder(kind: str, device):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.log_severity_level = 3          # it warns about every shape node
    options.add_provider_for_devices([device], {})
    return ort.InferenceSession(str(encoder_path(kind)), options)


# ----------------------------------------------------- the known picture
def _known() -> dict:
    with np.load(app_paths.bundled_path("models", "sam", "gpu_check.npz")) as data:
        return dict(data)


def _verify(predictor, encoder, kind: str, known: dict) -> None:
    """Encode the known picture with `encoder`; raise unless the selection
    matches the stored one."""
    predictor.set_image(known["picture"], encoder)
    mask = predictor.predict([tuple(known["point"])], [1]) > 0
    wanted = np.unpackbits(known[kind])[:mask.size].reshape(mask.shape) > 0
    iou = float((mask & wanted).sum() / max(1, (mask | wanted).sum()))
    if iou < MIN_IOU:
        raise GpuUnavailable(f"wrong result for the {kind} model (IoU {iou:.3f})")


def _encode_ms(predictor, encoder, picture, runs: int) -> float:
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        predictor.set_image(picture, encoder)
        times.append((time.perf_counter() - start) * 1000)
    return min(times)


# ------------------------------------------------------- the check process
def check_devices() -> dict:
    """Find a card that computes correctly and faster than the CPU."""
    from labeling_tool.core.sam import sam2_predictor
    try:
        found = devices()
    except Exception as exc:  # noqa: BLE001 - any failure means: use the CPU
        return {"ok": False, "reason": f"{type(exc).__name__}: {exc}"[:500]}
    if not found:
        return {"ok": False, "reason": "no graphics card"}
    known, reasons, cpu_ms = _known(), [], None
    predictors = {kind: sam2_predictor.load(kind) for kind in KINDS}
    for device in found[:3]:
        name = _device_name(device)
        try:
            for kind in KINDS:
                encoder = open_encoder(kind, device)
                _verify(predictors[kind], encoder, kind, known)
                gpu_ms = _encode_ms(predictors[kind], encoder, known["picture"], 3)
                del encoder
                if cpu_ms is None:
                    cpu_ms = _encode_ms(predictors[kind], None, known["picture"], 2)
                if gpu_ms > cpu_ms * MAX_TIME_RATIO:
                    raise GpuUnavailable(
                        f"not faster than the CPU ({gpu_ms:.0f} ms, CPU {cpu_ms:.0f} ms)")
        except Exception as exc:  # noqa: BLE001
            reasons.append(f"{name}: {exc}"[:300])
            continue
        return {"ok": True, "device": list(_device_id(device)), "name": name,
                "gpu_ms": round(gpu_ms), "cpu_ms": round(cpu_ms)}
    return {"ok": False, "reason": " | ".join(reasons)}


def run_check(out: str) -> int:
    """`--gpu-check=<file>`: the result as JSON (a windowed exe has no stdout)."""
    result = check_devices()
    tmp = Path(out + ".tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    os.replace(tmp, out)
    return 0


def _check_command(out: Path) -> tuple[list[str], str | None]:
    if app_paths.is_frozen():
        return [sys.executable, f"{CHECK_ARG}={out}"], None
    return ([sys.executable, "-m", "labeling_tool.app", f"{CHECK_ARG}={out}"],
            str(app_paths.REPO_ROOT))


# ------------------------------------------------------------- the engine
class GpuEngine:
    """Whether SAM encodes on the graphics card, for the whole process.

    `encoder(kind)` is what the predictors ask before every encode: a ready
    session, or None for the CPU."""

    def __init__(self, home: Path | None = None):
        self._home = home
        self._lock = threading.Lock()
        self._encoders: dict = {}
        self._threads: list[threading.Thread] = []
        self._run = 0
        self._child: subprocess.Popen | None = None
        self._listeners: list = []
        self.state = CPU
        self.name = ""          # the card, once in use
        self.reason = ""        # why not, for the log

    # -- state
    def add_listener(self, notify) -> None:
        """`notify()` is called on every change, from any thread."""
        self._listeners.append(notify)

    def remove_listener(self, notify) -> None:
        if notify in self._listeners:
            self._listeners.remove(notify)

    def _set(self, state: str, name: str = "", reason: str = "") -> None:
        self.state, self.name, self.reason = state, name, reason
        if state == GPU:
            vlog().info("SAM runs on the GPU: %s", name)
        elif state == CPU:
            vlog().info("SAM runs on the CPU: %s", reason)
        for notify in list(self._listeners):
            try:
                notify()
            except RuntimeError:                # its window is gone
                self.remove_listener(notify)

    def encoder(self, kind: str):
        return self._encoders.get(kind) if self.state == GPU else None

    # -- files
    def _file(self, name: str) -> Path:
        return (self._home or app_paths.user_data_home()) / name

    def _version_key(self) -> str:
        import onnxruntime as ort
        from labeling_tool.update.version import read_build_info
        return f"{read_build_info().version} ort-{ort.__version__}"

    def _load_result(self) -> dict | None:
        try:
            data = json.loads(self._file(STATE_NAME).read_text(encoding="utf-8"))
            fresh = 0 <= time.time() - float(data["time"]) < RESULT_DAYS * 86400
            if data["key"] == self._version_key() and fresh:
                return dict(data["result"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _save_result(self, result: dict) -> None:
        path = self._file(STATE_NAME)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"key": self._version_key(), "time": time.time(),
                                       "result": result}), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            vlog().warning("could not save %s: %s", path, exc)

    def forget(self) -> None:
        """Drop the saved result, so that the next start checks again."""
        for name in (STATE_NAME, RUNNING_NAME):
            with contextlib.suppress(OSError):
                self._file(name).unlink(missing_ok=True)

    @contextlib.contextmanager
    def running(self):
        """Around every use of the card in this process. If the app dies in
        it, the mark stays and the next start keeps to the CPU."""
        mark = self._file(RUNNING_NAME)
        with contextlib.suppress(OSError):
            mark.touch()
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                mark.unlink(missing_ok=True)

    # -- life. Every start and stop begins a new run; a thread left over from
    # an older run sees that and changes nothing any more.
    def start(self) -> None:
        """Look for a usable card in the background."""
        if self.state != CPU:
            return
        if os.environ.get(DEVICE_ENV, "").strip().lower() == "cpu":
            self._set(CPU, reason=f"{DEVICE_ENV}=cpu")
            return
        with self._lock:
            self._run += 1
            run = self._run
        self._set(CHECKING)
        thread = threading.Thread(target=self._prepare, args=(run,), name="sam-gpu",
                                  daemon=True)
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()

    def stop(self, reason: str = "turned off") -> None:
        """Back to the CPU, at once; a check under way is ended."""
        with self._lock:
            self._run += 1
            child, self._child = self._child, None
        if child is not None:
            with contextlib.suppress(OSError):
                child.kill()
        self._encoders = {}
        if self.state != CPU:
            self._set(CPU, reason=reason)

    def shutdown(self, wait: float = 15.0) -> None:
        """Before the process ends: nothing may still be starting the card."""
        self.stop("the app is closing")
        for thread in self._threads:
            thread.join(wait)

    def fail(self, exc: Exception) -> None:
        """The card failed in use: the CPU from now on, in this run."""
        self._encoders = {}
        vlog().warning("SAM on the GPU failed: %s: %s", type(exc).__name__, exc)
        self._set(CPU, reason=f"failed in use: {exc}"[:300])

    def _prepare(self, run: int) -> None:
        try:
            result = self._checked(run)
            if run != self._run:
                return
            if not result.get("ok"):
                raise GpuUnavailable(result.get("reason") or "check failed")
            encoders = self._open(tuple(result["device"]), run)
            with self._lock:
                if run != self._run:
                    return
                self._encoders = encoders
            self._set(GPU, name=result.get("name") or "GPU")
        except Exception as exc:  # noqa: BLE001 - the CPU always works
            if run == self._run:
                self._set(CPU, reason=str(exc)[:500])

    def _checked(self, run: int) -> dict:
        mark = self._file(RUNNING_NAME)
        if mark.exists():
            result = {"ok": False, "reason": "the app ended while using the card"}
            self._save_result(result)
            with contextlib.suppress(OSError):
                mark.unlink()
            return result
        result = self._load_result()
        if result is None:
            result = self._run_check(run)
            if run == self._run:
                self._save_result(result)
        return result

    def _run_check(self, run: int) -> dict:
        out = self._file(f"gpu-check-{os.getpid()}-{run}.json")
        command, cwd = _check_command(out)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            for old in out.parent.glob("gpu-check-*.json*"):   # its app was killed
                old.unlink(missing_ok=True)
            with self._lock:
                if run != self._run:
                    return {"ok": False, "reason": "stopped"}
                child = self._child = subprocess.Popen(
                    command, cwd=cwd, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                code = child.wait(CHECK_SECONDS)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                return {"ok": False, "reason": f"check took over {CHECK_SECONDS} s"}
            if code != 0:
                return {"ok": False, "reason": f"check process ended with {code}"}
            return dict(json.loads(out.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            return {"ok": False, "reason": f"check could not run: {exc}"}
        finally:
            with contextlib.suppress(OSError):
                out.unlink(missing_ok=True)

    def _open(self, wanted: tuple[int, int], run: int) -> dict:
        """This process's own encoders, warmed up and checked again: a new
        driver may have changed what the saved result says."""
        from labeling_tool.core.sam import sam2_predictor
        with self.running():
            device = next((d for d in devices() if _device_id(d) == wanted), None)
            if device is None:
                self.forget()
                raise GpuUnavailable("the checked card is gone")
            known, encoders = _known(), {}
            for kind in KINDS:
                if run != self._run:
                    break
                encoders[kind] = open_encoder(kind, device)
                _verify(sam2_predictor.load(kind), encoders[kind], kind, known)
        return encoders


_engine: GpuEngine | None = None


def engine() -> GpuEngine:
    global _engine
    if _engine is None:
        _engine = GpuEngine()
    return _engine
