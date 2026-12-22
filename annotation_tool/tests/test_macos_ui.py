"""macOS differences of the few-shot tool: key names and trackpad wheel."""
import re

import pytest
from PIL import Image
from PyQt5.QtCore import QPoint, QPointF, Qt
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtWidgets import QAbstractButton, QApplication, QLabel, QWidget

from annotation_tool.tests.test_smoke_ui import _Dummy
from labeling_tool.core import i18n
from labeling_tool.core.i18n import key_names

PC_KEY = re.compile(r"Ctrl|(?<![A-Za-z])Del(?![A-Za-z])")


@pytest.fixture
def window(monkeypatch, tmp_path):
    Image.new("RGB", (10, 8)).save(tmp_path / "a.jpg")
    from annotation_tool.segmenter import base as base_mod
    monkeypatch.setattr(base_mod, "build_segmenter", lambda *a, **k: _Dummy())
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
    made = []

    def make():
        from annotation_tool.ui.main_window import MainWindow
        w = MainWindow(dataset_dir=str(tmp_path))
        w.load_index(0)
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()


def _shown_texts(root: QWidget):
    yield root.statusBar().currentMessage()
    for w in [root] + root.findChildren(QWidget):
        yield w.toolTip()
        if isinstance(w, (QLabel, QAbstractButton)):
            yield w.text()


def test_the_few_shot_window_shows_no_pc_key_on_macos(window, monkeypatch):
    monkeypatch.setattr(key_names, "is_macos", lambda: True)
    w = window()
    for code in i18n.LANGUAGES:
        i18n.set_language(code)
        QApplication.processEvents()
        for text in _shown_texts(w):
            assert not PC_KEY.search(text), (code, text)
    assert "⌘S" in w.btn_save.text()


def test_the_few_shot_window_keeps_ctrl_off_macos(window, monkeypatch):
    monkeypatch.setattr(key_names, "is_macos", lambda: False)
    assert "Ctrl+S" in window().btn_save.text()


def _wheel(view, dx, dy):
    pos = QPointF(view.width() / 2, view.height() / 2)
    view.wheelEvent(QWheelEvent(pos, view.mapToGlobal(pos.toPoint()), QPoint(),
                                QPoint(dx, dy), Qt.NoButton, Qt.NoModifier,
                                Qt.NoScrollPhase, False))


def test_the_few_shot_canvas_ignores_a_wheel_event_without_vertical_movement(window):
    canvas = window().canvas
    start = canvas.transform().m11()
    _wheel(canvas, 0, 0)               # trackpad gesture begin / end
    _wheel(canvas, 40, 0)              # sideways scroll
    assert canvas.transform().m11() == pytest.approx(start)


def test_the_few_shot_canvas_keeps_its_mouse_wheel_step(window):
    canvas = window().canvas
    start = canvas.transform().m11()
    _wheel(canvas, 0, 120)
    assert canvas.transform().m11() == pytest.approx(start * 1.25)
    _wheel(canvas, 0, -120)
    assert canvas.transform().m11() == pytest.approx(start)
    _wheel(canvas, 0, 2)               # one small trackpad event
    assert start < canvas.transform().m11() < start * 1.01
