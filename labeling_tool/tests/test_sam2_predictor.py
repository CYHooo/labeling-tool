"""SAM2.1 small ONNX predictor (crack and generic models)."""
import cv2
import numpy as np
import pytest

from labeling_tool.core.sam import sam2_predictor as S

MEAN = np.array([123.675, 116.28, 103.53])
STD = np.array([58.395, 57.12, 57.375])


class _Encoder:
    def __init__(self):
        self.last = None

    def run(self, _outputs, feed):
        self.last = feed
        return [np.zeros((1, 256, 64, 64), np.float32),
                np.zeros((1, 32, 256, 256), np.float32),
                np.zeros((1, 64, 128, 128), np.float32)]


class _Decoder:
    def __init__(self, logits, iou):
        self.logits = np.asarray(logits, np.float32)[None]
        self.iou = np.asarray(iou, np.float32)[None]
        self.last = None

    def run(self, _outputs, feed):
        self.last = feed
        return [self.logits, self.iou]


def _left_half():
    m = np.full((256, 256), -1.0)
    m[:, :128] = 1.0
    return m


def _make(crop_px=512, logits=None, iou=(0.9,)):
    enc = _Encoder()
    dec = _Decoder([_left_half()] if logits is None else logits, iou)
    return S.Sam2OnnxPredictor(enc, dec, crop_px), enc, dec


def test_encoder_input_is_padded_square_and_normalized():
    p, enc, _ = _make()
    img = np.zeros((256, 512, 3), np.uint8)
    img[:] = (10, 20, 200)                                     # BGR
    p.set_image(img)
    x = enc.last["images"]
    assert x.shape == (1, 3, 1024, 1024) and x.dtype == np.float32
    assert np.allclose(x[0, :, 0, 0], (np.array([200, 20, 10]) - MEAN) / STD, atol=1e-4)
    assert (x[0, :, 600:, :] == 0).all()                       # padding stays 0


def test_points_scale_to_1024_as_int32_labels_without_padding_point():
    p, _, dec = _make()
    p.set_image(np.zeros((512, 512, 3), np.uint8))
    p.predict([(100, 50)], [1])
    assert dec.last["point_coords"].tolist() == [[[200.0, 100.0]]]
    assert dec.last["point_coords"].dtype == np.float32
    assert dec.last["point_labels"].tolist() == [[1]]
    assert dec.last["point_labels"].dtype == np.int32


def test_output_matches_a_non_square_crop():
    p, *_ = _make()
    p.set_image(np.zeros((300, 500, 3), np.uint8))
    m = p.predict([(5, 5)], [1])
    assert m.shape == (300, 500) and m.dtype == np.uint8
    assert set(np.unique(m)) == {0, 255}
    assert m[:, :240].all() and not m[:, 260:].any()


def test_output_matches_a_tall_crop():
    p, *_ = _make()
    p.set_image(np.zeros((500, 300, 3), np.uint8))
    m = p.predict([(5, 5)], [1])
    assert m.shape == (500, 300)
    assert m[:, :240].all() and not m[:, 260:].any()


def test_three_candidates_drop_a_whole_image_blowup():
    block = np.full((256, 256), -1.0)
    block[50:100, 50:100] = 1.0
    p, *_ = _make(1024, [np.ones((256, 256)), block, -np.ones((256, 256))],
                  (0.99, 0.8, 0.1))
    p.set_image(np.zeros((1024, 1024, 3), np.uint8))
    m = p.predict([(300, 300)], [1])
    assert m[300, 300] == 255 and 0 < (m > 0).mean() < 0.1


def test_predict_before_set_image_raises():
    p, *_ = _make()
    with pytest.raises(RuntimeError):
        p.predict([(1, 1)], [1])


def test_crop_sizes_per_model():
    assert S.CROP_PX == {"crack": 512, "generic": 1024}
    assert S.LazySam2Predictor("crack").crop_px == 512
    assert S.LazySam2Predictor("generic").crop_px == 1024


def test_lazy_predictor_opens_no_session_until_set_image(monkeypatch):
    opened = []

    def fake_load(kind, threads):
        opened.append(kind)
        return _make()[0]

    monkeypatch.setattr(S, "load", fake_load)
    p = S.LazySam2Predictor("crack")
    assert opened == []
    for _ in range(2):
        p.set_image(np.zeros((512, 512, 3), np.uint8))
    assert p.predict([(5, 5)], [1]).any()
    assert opened == ["crack"]                                 # loaded once


def test_lazy_predictor_raises_when_a_file_is_corrupt(tmp_path, monkeypatch):
    bad = tmp_path / "bad.onnx"
    bad.write_bytes(b"not a model")
    monkeypatch.setattr(S, "model_paths", lambda kind: (bad, bad))
    with pytest.raises(Exception):
        S.LazySam2Predictor("crack").set_image(np.zeros((8, 8, 3), np.uint8))


def test_models_available_needs_all_four_files(tmp_path, monkeypatch):
    real = S.model_paths
    monkeypatch.setattr(S, "model_paths", lambda kind: tuple(
        tmp_path / p.name for p in real(kind)))
    files = [p for kind in ("crack", "generic") for p in S.model_paths(kind)]
    assert len(set(files)) == 4
    for f in files:
        assert not S.models_available()
        f.write_bytes(b"x")
    assert S.models_available()


def test_bundled_crack_model_selects_a_line():
    img = np.full((512, 512, 3), 170, np.uint8)
    noise = np.random.default_rng(0).integers(-6, 7, img.shape)
    img = np.clip(img + noise, 0, 255).astype(np.uint8)
    line = np.zeros((512, 512), np.uint8)
    pts = np.array([[60, 250], [180, 270], [300, 240], [450, 265]])
    cv2.polylines(line, [pts], False, 255, 5)
    img[line > 0] = 45
    p = S.LazySam2Predictor("crack")
    p.set_image(img)
    m = p.predict([(180, 270)], [1]) > 0
    assert (m & (line > 0)).sum() / (line > 0).sum() > 0.7
    assert m.mean() < 0.05


def test_bundled_generic_model_selects_an_area():
    img = np.full((600, 800, 3), 180, np.uint8)
    img[200:400, 300:500] = 60
    p = S.LazySam2Predictor("generic")
    p.set_image(img)
    m = p.predict([(400, 300)], [1]) > 0
    want = np.zeros((600, 800), bool)
    want[200:400, 300:500] = True
    assert (m & want).sum() / (m | want).sum() > 0.8


def test_the_thread_count_reaches_both_sessions(monkeypatch):
    import onnxruntime as ort
    seen = []
    monkeypatch.setattr(ort, "InferenceSession", lambda path, options, providers: seen.append(
        (options.intra_op_num_threads, options.enable_cpu_mem_arena, providers)))
    S.load("crack", threads=3)
    S.load("generic")                                          # 0 = onnxruntime decides
    cpu = ["CPUExecutionProvider"]
    assert seen == [(3, False, cpu)] * 2 + [(0, False, cpu)] * 2
