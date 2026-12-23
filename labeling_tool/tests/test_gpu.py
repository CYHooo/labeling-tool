"""SAM on the graphics card: used only when proven, the CPU otherwise."""
import json
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication

from labeling_tool.core.sam import gpu, sam2_predictor

_app = QApplication.instance() or QApplication([])
GOOD = {"ok": True, "device": [1, 2], "name": "Card"}


def _device(vendor=1, device=2, **meta):
    return SimpleNamespace(device=SimpleNamespace(
        vendor_id=vendor, device_id=device, vendor="", metadata=meta))


class _Clock:
    """Time that passes only when a fake encoder says so: real times are off
    by any amount on a busy build machine."""
    now = 0.0


class _Session:
    """An encoder that behaves as told and counts its runs."""
    def __init__(self, error=None, value=0.0, seconds=0.0):
        self.error, self.value, self.seconds, self.runs = error, value, seconds, 0

    def run(self, _outputs, _feed):
        self.runs += 1
        _Clock.now += self.seconds
        if self.error:
            raise self.error
        return [np.full((1, 256, 64, 64), self.value, np.float32),
                np.zeros((1, 32, 256, 256), np.float32),
                np.zeros((1, 64, 128, 128), np.float32)]


class _Decoder:
    """Selects the left half, or the right one for a wrong embedding."""
    def run(self, _outputs, feed):
        left = feed["image_embeddings"].mean() < 0.5
        mask = np.full((1, 1, 256, 256), -1.0, np.float32)
        mask[..., :128] = 1.0 if left else -1.0
        mask[..., 128:] = -1.0 if left else 1.0
        return [mask, np.array([[0.9]], np.float32)]


@pytest.fixture
def cards(monkeypatch):
    """Fake models: the CPU encoder takes 60 ms. .gpu makes the card's."""
    rig = SimpleNamespace(cpu=_Session(seconds=0.06), gpu=lambda: _Session(),
                          devices=[_device()], opened=0)

    def open_encoder(_kind, _device):
        rig.opened += 1
        return rig.gpu()
    left = np.zeros((512, 512), bool)
    left[:, :256] = True
    known = {"picture": np.zeros((512, 512, 3), np.uint8), "point": np.array((9, 9)),
             **{kind: np.packbits(left) for kind in gpu.KINDS}}
    monkeypatch.setattr(gpu, "devices", lambda: list(rig.devices))
    monkeypatch.setattr(gpu, "open_encoder", open_encoder)
    monkeypatch.setattr(gpu, "_known", lambda: known)
    monkeypatch.setattr(sam2_predictor, "load", lambda kind, threads=0:
                        sam2_predictor.Sam2OnnxPredictor(rig.cpu, _Decoder(), 512))
    monkeypatch.setattr(gpu.time, "perf_counter", lambda: _Clock.now)
    monkeypatch.delenv(gpu.DEVICE_ENV)
    return rig


def _child(monkeypatch, code):
    monkeypatch.setattr(gpu, "_check_command",
                        lambda out: ([sys.executable, "-c", code, str(out)], None))


def _writes(result):
    return f"import sys; open(sys.argv[1], 'w').write({json.dumps(result)!r})"


def _started(tmp_path):
    engine = gpu.GpuEngine(tmp_path)
    engine.start()
    for thread in engine._threads:
        thread.join(20)
    return engine


# ------------------------------------------------------------- the check
def test_a_fast_and_correct_card_passes(cards):
    result = gpu.check_devices()
    assert result["ok"] and result["device"] == [1, 2]
    assert result["gpu_ms"] < result["cpu_ms"] == 60


def test_a_card_that_computes_nonsense_is_refused(cards):
    cards.gpu = lambda: _Session(value=1.0)
    result = gpu.check_devices()
    assert not result["ok"] and "wrong result" in result["reason"]


def test_a_card_returning_nan_is_refused(cards):
    cards.gpu = lambda: _Session(value=np.nan)
    assert "invalid numbers" in gpu.check_devices()["reason"]


@pytest.mark.parametrize("milliseconds, used", [(41, True), (43, False), (90, False)])
def test_a_card_must_take_clearly_less_time_than_the_cpu(cards, milliseconds, used):
    cards.gpu = lambda: _Session(seconds=milliseconds / 1000)       # the CPU: 60
    result = gpu.check_devices()
    assert result["ok"] == used
    if not used:
        assert "not faster" in result["reason"]


def test_a_card_that_fails_makes_way_for_the_next_one(cards):
    cards.devices = [_device(1, 1), _device(7, 7)]
    cards.gpu = lambda: _Session(error=RuntimeError("no") if cards.opened == 1 else None)
    assert gpu.check_devices()["device"] == [7, 7]


def test_no_card_and_no_plugin_are_reported_not_raised(cards, monkeypatch):
    cards.devices = []
    assert gpu.check_devices() == {"ok": False, "reason": "no graphics card"}

    def broken():
        raise ImportError("no plugin")
    monkeypatch.setattr(gpu, "devices", broken)
    assert "no plugin" in gpu.check_devices()["reason"]


def test_the_check_argument_writes_the_result_and_opens_no_window(cards, tmp_path, monkeypatch):
    from labeling_tool import app
    monkeypatch.setattr(app, "QApplication", None)
    out = tmp_path / "out.json"
    assert app.main([f"{gpu.CHECK_ARG}={out}"]) == 0
    assert json.loads(out.read_text())["ok"]


# ------------------------------------------------------------ the engine
def test_a_checked_card_is_used(cards, monkeypatch, tmp_path):
    _child(monkeypatch, _writes(GOOD))
    engine = _started(tmp_path)
    assert (engine.state, engine.name) == (gpu.GPU, "Card")
    assert all(engine.encoder(kind) is not None for kind in gpu.KINDS)
    assert not (tmp_path / gpu.RUNNING_NAME).exists()


@pytest.mark.parametrize("code, reason", [
    (_writes({"ok": False, "reason": "too slow"}), "too slow"),
    ("import os; os.abort()", "ended with"),            # the driver crashed
    ("pass", "could not run"),                          # no result written
    ("import sys; open(sys.argv[1], 'w').write('{')", "could not run"),
])
def test_a_failed_check_leaves_sam_on_the_cpu(cards, monkeypatch, tmp_path, code, reason):
    _child(monkeypatch, code)
    engine = _started(tmp_path)
    assert engine.state == gpu.CPU and reason in engine.reason
    assert engine.encoder("crack") is None and cards.opened == 0


def test_a_hanging_check_is_ended(cards, monkeypatch, tmp_path):
    monkeypatch.setattr(gpu, "CHECK_SECONDS", 0.5)
    _child(monkeypatch, "import time; time.sleep(60)")
    engine = _started(tmp_path)
    assert engine.state == gpu.CPU and "check took over" in engine.reason


def test_leftovers_of_a_killed_app_are_removed(cards, monkeypatch, tmp_path):
    (tmp_path / "gpu-check-1-1.json").touch()
    _child(monkeypatch, _writes(GOOD))
    _started(tmp_path)
    assert not list(tmp_path.glob("gpu-check-*"))


def test_the_result_is_remembered_until_it_is_old_or_the_version_changes(
        cards, monkeypatch, tmp_path):
    _child(monkeypatch, _writes(GOOD))
    _started(tmp_path)
    _child(monkeypatch, "raise SystemExit(3)")          # must not run again
    assert _started(tmp_path).state == gpu.GPU
    path = tmp_path / gpu.STATE_NAME
    saved = json.loads(path.read_text())
    for change in ({"time": saved["time"] - 8 * 86400}, {"key": "other"}, {"time": "x"}):
        path.write_text(json.dumps({**saved, **change}))
        assert _started(tmp_path).state == gpu.CPU


def test_a_saved_result_does_not_excuse_a_wrong_card(cards, monkeypatch, tmp_path):
    """A driver update after the check: this process checks once more."""
    _child(monkeypatch, _writes(GOOD))
    cards.gpu = lambda: _Session(value=1.0)
    engine = _started(tmp_path)
    assert engine.state == gpu.CPU and "wrong result" in engine.reason


def test_after_a_crash_in_the_card_the_next_start_keeps_to_the_cpu(cards, monkeypatch, tmp_path):
    _child(monkeypatch, _writes(GOOD))
    (tmp_path / gpu.RUNNING_NAME).touch()
    for _ in range(2):                                  # and it is remembered
        engine = _started(tmp_path)
        assert engine.state == gpu.CPU and "ended while using" in engine.reason
    engine.forget()                                     # as if a week had passed
    assert _started(tmp_path).state == gpu.GPU


def test_the_environment_can_keep_sam_on_the_cpu(cards, monkeypatch, tmp_path):
    monkeypatch.setenv(gpu.DEVICE_ENV, "cpu")
    engine = _started(tmp_path)
    assert engine.state == gpu.CPU and not engine._threads


def test_stopping_ends_a_check_under_way_and_starting_again_works(cards, monkeypatch, tmp_path):
    _child(monkeypatch, "import time; time.sleep(60)")
    engine = gpu.GpuEngine(tmp_path)
    engine.start()
    while engine._child is None:
        time.sleep(0.01)
    engine.stop()
    assert engine.state == gpu.CPU
    _child(monkeypatch, _writes(GOOD))
    engine.start()
    begin = time.monotonic()
    for thread in engine._threads:
        thread.join(20)
    assert time.monotonic() - begin < 15 and engine.state == gpu.GPU
    engine.shutdown()
    assert engine.state == gpu.CPU and engine.encoder("crack") is None


# ---------------------------------------------------------- the predictor
def _on(tmp_path, session):
    engine = gpu.GpuEngine(tmp_path)
    engine._encoders = {kind: session for kind in gpu.KINDS}
    engine.state = gpu.GPU
    return engine


def test_the_predictor_encodes_on_the_card(cards, tmp_path):
    session = _Session()
    p = sam2_predictor.LazySam2Predictor("crack", engine=_on(tmp_path, session))
    p.set_image(np.zeros((512, 512, 3), np.uint8))
    assert (session.runs, cards.cpu.runs) == (1, 0)
    assert p.predict([(9, 9)], [1])[:, :250].all()


@pytest.mark.parametrize("session", [_Session(error=RuntimeError("device lost")),
                                     _Session(value=np.nan)])
def test_a_card_failing_in_use_costs_no_click(cards, tmp_path, session):
    session.runs = 0
    engine = _on(tmp_path, session)
    p = sam2_predictor.LazySam2Predictor("crack", engine=engine)
    for _ in range(2):
        p.set_image(np.zeros((512, 512, 3), np.uint8))
        assert p.predict([(9, 9)], [1])[:, :250].all()
    assert (session.runs, cards.cpu.runs) == (1, 2)     # not tried again
    assert engine.state == gpu.CPU and "failed in use" in engine.reason


# ------------------------------------------------------------- the window
@pytest.fixture
def window(tmp_path, monkeypatch):
    from labeling_tool.session.manifest import Manifest
    from labeling_tool.session.workspace import Workspace
    from labeling_tool.ui.main_window import ViewerMainWindow
    ws = Workspace(root=tmp_path, session_id=45)
    ws.ensure()
    monkeypatch.setattr("PyQt5.QtWidgets.QMessageBox.warning", lambda *a, **k: None)
    win = ViewerMainWindow(ws, Manifest(session_id=45, base=""), None)
    yield win
    # Never shown, the window does not take its help dialog along, and other
    # tests count the dialogs on screen.
    if getattr(win, "_help_dialog", None) is not None:
        win._help_dialog.close()
    win.close()


def test_nothing_about_the_gpu_is_offered_in_the_tool_panel(window):
    from PyQt5.QtWidgets import QAbstractButton, QLabel
    texts = [w.text() for kind in (QAbstractButton, QLabel)
             for w in window._panel_layout.parentWidget().findChildren(kind)]
    assert texts and not [t for t in texts if "GPU" in t]


def test_the_help_window_tells_what_sam_runs_on(window):
    for state, wanted in ((gpu.CHECKING, "…"), (gpu.GPU, "Card"), (gpu.CPU, "CPU")):
        gpu.engine()._set(state, name="Card")
        window._show_help()
        assert wanted in window._lbl_sam_device.text()


def test_a_refused_card_is_tried_again_the_next_day_a_crashed_one_later(
        cards, monkeypatch, tmp_path):
    engine = gpu.GpuEngine(tmp_path)
    now = time.time()
    for result, days in ((GOOD, 7), ({"ok": False}, 1), ({"ok": False, "crashed": True}, 7)):
        engine._save_result(result)
        for age, known in ((days - 0.1, True), (days + 0.1, False)):
            monkeypatch.setattr(gpu.time, "time", lambda: now + age * 86400)
            assert (engine._load_result() is not None) == known, (result, age)
        monkeypatch.setattr(gpu.time, "time", lambda: now)


# -------------------------------------------------------- the real models
def test_the_cpu_still_computes_the_stored_selection():
    """Guards onnxruntime upgrades: 1.25.1 and 1.27.0 return wrong features
    on the CPU, without any error. The full-precision files show it."""
    import onnxruntime as ort
    known = gpu._known()
    for kind in gpu.KINDS:
        options = ort.SessionOptions()
        options.log_severity_level = 3
        full = ort.InferenceSession(str(gpu.encoder_path(kind)), options,
                                    providers=["CPUExecutionProvider"])
        predictor = sam2_predictor.load(kind)
        for encoder in (full, None):
            gpu._verify(predictor, encoder, kind, known)
