"""macOS differences of the labeling window: key names, Backspace, fonts, wheel.

macOS is simulated by patching key_names.is_macos(); nothing here needs a Mac.
"""
import re

import pytest
from PyQt5.QtCore import QPoint, QPointF, Qt
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (QAbstractButton, QApplication, QLabel, QWidget)

from labeling_tool.core import i18n
from labeling_tool.core.bbox.oriented_box import OrientedBox
from labeling_tool.core.i18n import key_names
from labeling_tool.core.wheel_zoom import wheel_zoom_factor
from labeling_tool.tests.test_side_panel import BBOX, _make_window

# what must not reach a Mac user: the PC modifier and the PC delete key
PC_KEY = re.compile(r"Ctrl|(?<![A-Za-z])Del(?![A-Za-z])")


@pytest.fixture
def macos(monkeypatch):
    monkeypatch.setattr(key_names, "is_macos", lambda: True)


@pytest.fixture
def not_macos(monkeypatch):
    monkeypatch.setattr(key_names, "is_macos", lambda: False)


# ---------------------------------------------------------------- key names
@pytest.mark.parametrize("pc, mac", [
    ("Ctrl+S", "⌘S"),
    ("S / Ctrl+S", "S / ⌘S"),
    ("Ctrl+Y / Ctrl+Shift+Z", "⌘Y / ⇧⌘Z"),
    ("Save (Ctrl+S)", "Save (⌘S)"),
    ("Ctrl+Z=마지막 포인트 취소", "⌘Z=마지막 포인트 취소"),
    ("휠 버튼 드래그 / Ctrl+드래그", "휠 버튼 드래그 / ⌘+드래그"),
    ("middle-drag / Ctrl+drag pan", "middle-drag / ⌘+drag pan"),
    ("中键拖动 / Ctrl+拖拽", "中键拖动 / ⌘+拖拽"),
    ("Esc cancels, Del deletes.", "Esc cancels, ⌫ deletes."),
    ("Esc=취소 · Del=삭제", "Esc=취소 · ⌫=삭제"),
    ("Delete photo", "Delete photo"),
    ("Enter confirm", "Enter confirm"),
])
def test_mac_key_names(pc, mac):
    assert key_names.mac_key_names(pc) == mac


def test_key_names_follow_the_platform(macos):
    assert key_names.platform_key_names("Ctrl+Z") == "⌘Z"


def test_key_names_are_untouched_off_macos(not_macos):
    assert key_names.platform_key_names("Ctrl+Shift+Z / Del") == "Ctrl+Shift+Z / Del"


def test_the_tables_do_name_pc_keys():
    # guards the two walks below against passing on an empty haystack
    for code in i18n.LANGUAGES:
        hits = [k for k, v in i18n.TRANSLATIONS[code].items() if PC_KEY.search(v)]
        # (few are left since the how-to lines moved into the help text)
        assert len(hits) >= 1, code


def test_no_string_names_a_pc_key_on_macos(macos, tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    for code in i18n.LANGUAGES:
        i18n.set_language(code)
        for key in i18n.TRANSLATIONS[code]:
            assert not PC_KEY.search(i18n.tr(key)), (code, key, i18n.tr(key))


def test_every_string_is_unchanged_off_macos(not_macos, tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    for code in i18n.LANGUAGES:
        i18n.set_language(code)
        for key, raw in i18n.TRANSLATIONS[code].items():
            assert i18n.tr(key) == raw, (code, key)


def test_values_filled_into_a_string_are_never_rewritten(macos):
    # a file called "Ctrl+S.jpg" stays that; only the tool's own text changes
    assert "Ctrl+S.jpg" in i18n.tr("brush_saved", p="Ctrl+S.jpg")


def _shown_texts(root: QWidget):
    for w in [root] + root.findChildren(QWidget):
        yield w, w.toolTip()
        if isinstance(w, (QLabel, QAbstractButton)):
            yield w, w.text()
        full = getattr(w, "full_text", None)
        if callable(full):
            yield w, full()


def test_the_labeling_window_shows_no_pc_key_on_macos(macos, tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        for code in i18n.LANGUAGES:
            i18n.set_language(code)
            QApplication.processEvents()
            for widget, text in _shown_texts(win):
                assert not PC_KEY.search(text), (code, widget.objectName(), text)
        assert win.btn_save.toolTip().endswith("S / ⌘S")
        assert "⇧⌘Z" in win._btn_redo.toolTip()
        assert "⌘Z" in win._btn_undo.toolTip()
    finally:
        win.close()


def test_the_labeling_window_keeps_ctrl_off_macos(not_macos, tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        assert "S / Ctrl+S" in win.btn_save.toolTip()
        assert "Ctrl+Y / Ctrl+Shift+Z" in win._btn_redo.toolTip()
    finally:
        win.close()


# ---------------------------------------------------------------- Backspace
def _window_with_a_selected_area(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    win._tool_picker.setCurrentIndex(BBOX)
    inter = win.canvas.bbox_interaction
    inter.boxes.append(OrientedBox(4, 4, 2, 2, 0.0))
    inter.selected_idx = 0
    win.activateWindow()
    QApplication.processEvents()
    return win, inter


@pytest.mark.parametrize("key", [Qt.Key_Delete, Qt.Key_Backspace])
def test_delete_and_backspace_remove_the_selected_repair_area(key, tmp_path, monkeypatch):
    win, inter = _window_with_a_selected_area(tmp_path, monkeypatch)
    try:
        QTest.keyClick(win.canvas, key)
        QApplication.processEvents()
        assert inter.boxes == []
    finally:
        win.close()


@pytest.mark.parametrize("key, left", [(Qt.Key_Backspace, "1"), (Qt.Key_Delete, "12")])
def test_editing_keys_in_the_brush_size_box_edit_its_text(key, left, tmp_path, monkeypatch):
    win, inter = _window_with_a_selected_area(tmp_path, monkeypatch)
    try:
        box = win._spn_brush_size
        box.setEnabled(True)
        box.setFocus()
        QApplication.processEvents()
        edit = box.lineEdit()
        assert QApplication.focusWidget() in (box, edit)   # the key goes to it
        edit.setText("12")
        edit.setCursorPosition(2)
        QTest.keyClick(edit, key)
        QApplication.processEvents()
        assert edit.text() == left
        assert len(inter.boxes) == 1          # the repair area is still there
    finally:
        win.close()


# ---------------------------------------------------------------- fonts
def test_monospace_text_asks_for_menlo_on_macos_only():
    from labeling_tool.core.window import styles
    plain = styles.platform_fonts(styles.STYLESHEET_TEMPLATE, macos=False)
    mac = styles.platform_fonts(styles.STYLESHEET_TEMPLATE, macos=True)
    assert plain == styles.STYLESHEET_TEMPLATE
    assert "Menlo" not in plain and plain.count("font-family: monospace;") == 1
    assert mac.count("font-family: Menlo, monospace;") == 1
    assert not re.search(r"font-family:\s*monospace", mac)
    assert mac.replace("Menlo, ", "") == plain     # nothing else differs


def test_this_machine_gets_the_stylesheet_of_its_platform():
    import sys
    from labeling_tool.core.window import styles
    assert styles.STYLESHEET == styles.platform_fonts(
        styles.STYLESHEET_TEMPLATE, macos=sys.platform == "darwin")


# ---------------------------------------------------------------- wheel
def test_one_mouse_notch_is_one_full_step():
    assert wheel_zoom_factor(0, 120, 1.15) == pytest.approx(1.15)
    assert wheel_zoom_factor(0, -120, 1.15) == pytest.approx(1 / 1.15)
    assert wheel_zoom_factor(0, -120, 1.25) == pytest.approx(0.8)


def test_a_fast_mouse_event_is_still_one_step_as_before():
    assert wheel_zoom_factor(0, 240, 1.15) == pytest.approx(1.15)
    assert wheel_zoom_factor(0, -360, 1.15) == pytest.approx(1 / 1.15)


def test_small_trackpad_deltas_add_up_to_a_notch():
    total = 1.0
    for _ in range(60):
        total *= wheel_zoom_factor(0, 2, 1.15)
    assert total == pytest.approx(1.15)
    assert 1.0 < wheel_zoom_factor(0, 2, 1.15) < 1.01


def test_no_vertical_movement_is_no_zoom():
    assert wheel_zoom_factor(0, 0, 1.15) is None
    assert wheel_zoom_factor(40, 0, 1.15) is None


def test_a_mostly_sideways_swipe_is_no_zoom():
    assert wheel_zoom_factor(30, 4, 1.15) is None
    assert wheel_zoom_factor(-30, -4, 1.15) is None
    assert wheel_zoom_factor(4, 30, 1.15) is not None


def _wheel(widget, dx, dy):
    pos = QPointF(widget.width() / 2, widget.height() / 2)
    event = QWheelEvent(pos, widget.mapToGlobal(pos.toPoint()), QPoint(), QPoint(dx, dy),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    widget.wheelEvent(event)


def test_the_canvas_zooms_gently_on_a_trackpad(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        canvas = win.canvas
        start = canvas.viewport.scale
        _wheel(canvas, 0, 120)
        assert canvas.viewport.scale == pytest.approx(start * 1.15)
        _wheel(canvas, 0, -120)
        assert canvas.viewport.scale == pytest.approx(start)
        _wheel(canvas, 0, 2)                       # one small trackpad event
        assert start < canvas.viewport.scale < start * 1.01
        before = canvas.viewport.scale
        _wheel(canvas, 30, 3)                      # sideways swipe
        _wheel(canvas, 0, 0)                       # gesture begin / end
        assert canvas.viewport.scale == before
    finally:
        win.close()


def test_the_add_category_button_follows_the_dark_theme():
    """Without a rule of its own it was drawn white on the dark panel."""
    from PyQt5.QtWidgets import QApplication
    from labeling_tool.core.window.class_picker import ClassPicker
    from labeling_tool.core.window.styles import STYLESHEET
    assert QApplication.instance() is not None
    picker = ClassPicker("Category")
    picker.setStyleSheet(STYLESHEET)
    for enabled in (True, False):
        picker.set_add_enabled(enabled, "")
        img = picker.add_button.grab().toImage()
        assert img.pixelColor(img.width() // 2, 4).lightness() < 90, enabled
    picker.deleteLater()
