"""The labeling window with classes named in three languages, and with
retired classes (design 2026-12-31, section 4)."""
import cv2
import numpy as np
import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from labeling_tool.core import classes as C
from labeling_tool.core import i18n
from labeling_tool.core.window import ui_builder
from labeling_tool.session import mask_store
from labeling_tool.tests.test_class_names import LISTING
from labeling_tool.tests.test_tool_panel import (   # noqa: F401 - make_win is a fixture
    BBOX, BRUSH, SAM, SIZE, VIEW, _FILES, _click, _settle, make_win,
)

_app = QApplication.instance() or QApplication([])

# The four classes the server is seeded with, as it lists them. Kept here,
# in a test: the program itself holds no class name but crack / spalling.
SEEDED = {"classes": LISTING["classes"][:2] + [
    {"classId": 3, "name": "백태", "names": {"ko": "백태", "en": "Efflorescence", "zh": "白华"},
     "kind": "area", "color": "#3C8CFF", "builtin": False},
    {"classId": 4, "name": "누수", "names": {"ko": "누수", "en": "Water leakage", "zh": "渗水"},
     "kind": "area", "color": "#FFAA00", "builtin": False},
    {"classId": 5, "name": "철근 노출",
     "names": {"ko": "철근 노출", "en": "Exposed rebar", "zh": "钢筋外露"},
     "kind": "area", "color": "#B05CFF", "builtin": False},
    {"classId": 6, "name": "타일 탈락",
     "names": {"ko": "타일 탈락", "en": "Tile detachment", "zh": "瓷砖脱落"},
     "kind": "area", "color": "#00C8C8", "builtin": False},
], "retired": [], "canAdd": True}
SEEDED_NAMES = {
    "ko": ["균열", "박리", "백태", "누수", "철근 노출", "타일 탈락"],
    "zh": ["裂缝", "剥落", "白华", "渗水", "钢筋外露", "瓷砖脱落"],
    "en": ["Crack", "Spalling", "Efflorescence", "Water leakage", "Exposed rebar",
           "Tile detachment"],
}


def _key(win, key):
    # Spelled out here (not imported): CI finds the files that press keys by
    # their text and runs them one at a time on Windows.
    win.activateWindow()
    QTest.keyClick(win.canvas, key)
    QApplication.processEvents()


def _picker_names(picker):
    """The names in a picker, without the number key in front."""
    return [picker.combo.itemText(i).split(None, 1)[1] for i in range(picker.combo.count())]


def _toggle_names(win):
    return [box.property("class_name") for box in win._class_toggles.boxes()]


def _save_mask(win, values: dict, photo=0):
    """Give a photo a saved label mask: {class id: (rows, cols) slices}."""
    label = np.zeros((SIZE, SIZE), np.uint8)
    for cid, (rows, cols) in values.items():
        label[rows, cols] = cid
    win.output_dir.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(win.output_dir / mask_store.mask_name(_FILES[photo])), label)
    return label


# ------------------------------------------------------------ names
def test_pickers_and_switches_follow_the_language_at_once(make_win):
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    for code in ("zh", "en", "ko"):
        i18n.set_language(code)
        assert _picker_names(win._class_picker_brush) == SEEDED_NAMES[code]
        assert _picker_names(win._class_picker_sam) == SEEDED_NAMES[code]
        assert _toggle_names(win) == SEEDED_NAMES[code]
        name = SEEDED_NAMES[code][3]
        assert win._class_toggles.box(4).toolTip() == i18n.tr("class_toggle_tip", cat=name)


def test_the_status_bar_names_the_class_in_the_language(make_win):
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    i18n.set_language("zh")
    win._set_current_class(5)
    assert win.status.currentMessage() == "种类：钢筋外露"
    i18n.set_language("en")
    # the language change leaves no line in the old language behind
    assert "钢筋外露" not in win.status.currentMessage()
    win._set_current_class(6)
    assert win.status.currentMessage() == "Type: Tile detachment"


def test_a_language_change_keeps_the_class_and_what_is_hidden(make_win):
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    win._set_current_class(4)
    win._class_toggles.box(3).click()
    i18n.set_language("zh")
    assert win.canvas.current_class_id == 4
    assert win._class_picker_brush.current_class() == 4
    assert not win._class_toggles.box(3).isChecked() and 3 in win.canvas.hidden_classes


def test_a_missing_language_shows_the_korean_name(make_win):
    win = make_win()
    win._apply_class_registry(C.parse_classes(LISTING), "ok")     # 누수 has no English
    i18n.set_language("en")
    assert _picker_names(win._class_picker_brush) == [
        "Crack", "Spalling", "Efflorescence", "누수"]


def test_the_ai_selection_message_names_the_class_in_the_language(make_win):
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    i18n.set_language("zh")
    assert win._sam_committed_to(3) == i18n.tr("sam_committed_to", cat="白华")


@pytest.mark.parametrize("can_add", [True, False])
def test_the_seeded_classes_fit_the_narrowest_panel(make_win, can_add):
    win = make_win()
    win._client = object() if can_add else None                   # with and without "+"
    win._apply_class_registry(C.parse_classes({**SEEDED, "canAdd": can_add}), "ok")
    assert win._class_picker_brush.add_button.isHidden() != can_add
    side = win._splitter.widget(2)
    win._splitter.setSizes([280, 10_000, 0])
    scroll = win._panel_scroll
    toggles = win._class_toggles
    for code in ("ko", "zh", "en"):
        i18n.set_language(code)
        for tool in (VIEW, BRUSH, SAM, BBOX):
            win._tool_picker.setCurrentIndex(tool)
            _settle()
            where = (code, tool)
            assert side.width() == ui_builder.PANEL_MIN_WIDTH, where
            assert not scroll.verticalScrollBar().isVisible(), where
            assert not scroll.horizontalScrollBar().isVisible(), where
            assert scroll.widget().minimumSizeHint().width() <= scroll.viewport().width(), where
            # six classes are three rows: the switches do not scroll either,
            # and no row is cut off at the bottom of their box
            assert not toggles.verticalScrollBar().isVisible(), where
            assert max(b.geometry().bottom() for b in toggles.boxes()) < \
                toggles.viewport().height(), where
        # Korean and Chinese names are readable in full. Two columns of the
        # narrowest panel hold about 110 px of name, less than the longest
        # English ones need: those are cut with "…" (never widening the
        # panel) and keep the whole name in the tooltip.
        for box, name in zip(toggles.boxes(), SEEDED_NAMES[code]):
            if code == "en" and box.text() != name:
                assert box.text().endswith("…") and name.startswith(box.text()[:-1])
                assert len(box.text()) >= 8, box.text()
                assert name in box.toolTip()
            else:
                assert box.text() == name, (code, box.text())
        combo = win._class_picker_brush.combo
        longest = max(combo.fontMetrics().horizontalAdvance(combo.itemText(i))
                      for i in range(combo.count()))
        win._tool_picker.setCurrentIndex(BRUSH)
        _settle()
        # swatch, frame and the drop-down arrow take about 60 px of the box
        assert longest + 60 <= combo.width(), (code, longest, combo.width())


def test_a_wider_panel_shows_the_names_it_had_to_cut(make_win):
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    i18n.set_language("en")
    long_name = "Tile detachment and delamination"
    win._apply_class_registry(win.class_registry.with_class(
        C.LabelClass(8, long_name, "area", "#FF5CC8")), "ok")
    win._splitter.setSizes([280, 10_000, 0])
    _settle()
    box = win._class_toggles.box(8)
    cut = box.text()
    assert cut.endswith("…") and box.toolTip() == i18n.tr("class_toggle_tip", cat=long_name)
    win._splitter.setSizes([280, 400, 700])
    _settle()
    assert len(win._class_toggles.box(8).text()) > len(cut)
    assert [b.text() for b in win._class_toggles.boxes()][:6] == SEEDED_NAMES["en"]
    win._splitter.setSizes([280, 10_000, 0])
    _settle()
    assert win._class_toggles.box(8).text() == cut, "and cuts them again when narrowed"


# ------------------------------------------------------------ retired
def _with_retired(make_win, mask=None):
    """Classes 3 / 4 in use, 7 retired; photo 1 has pixels of `mask`."""
    win = make_win()
    win._apply_class_registry(C.parse_classes(LISTING), "ok")
    if mask:
        _save_mask(win, mask)
        win._show_image(0, force_reload=True)
        _settle()
    return win


_HAS_7 = {7: (slice(10, 20), slice(10, 20)), 3: (slice(30, 40), slice(10, 20))}


def test_a_retired_class_cannot_be_chosen(make_win):
    win = _with_retired(make_win, _HAS_7)
    for picker in (win._class_picker_brush, win._class_picker_sam):
        assert [picker.combo.itemData(i) for i in range(picker.combo.count())] == [1, 2, 3, 4]
    win._set_current_class(3)
    win._set_current_class(7)
    assert win.canvas.current_class_id == 3


def test_number_keys_skip_retired_classes(make_win):
    win = make_win()
    listing = {**LISTING, "retired": [{**LISTING["retired"][0], "classId": 3},],
               "classes": LISTING["classes"][:2] + [
                   {**LISTING["classes"][2], "classId": 5},
                   {**LISTING["classes"][3], "classId": 6}]}
    win._apply_class_registry(C.parse_classes(listing), "ok")     # 3 retired; 5, 6 in use
    win._tool_picker.setCurrentIndex(BRUSH)
    _key(win, Qt.Key_3)
    assert win.canvas.current_class_id == 5, "the third class in the list, not id 3"
    _key(win, Qt.Key_4)
    assert win.canvas.current_class_id == 6
    _key(win, Qt.Key_5)
    assert win.canvas.current_class_id == 6, "no fifth class"
    assert win._class_picker_brush.combo.itemText(2).startswith("3 ")


def test_a_retired_class_has_a_switch_only_where_a_photo_has_it(make_win):
    win = _with_retired(make_win, _HAS_7)
    assert win._class_toggles.class_ids() == [1, 2, 3, 4, 7]
    box = win._class_toggles.box(7)
    assert box.property("class_name") == "들뜸"
    assert box.toolTip() == i18n.tr("class_toggle_tip_retired", cat="들뜸")
    i18n.set_language("en")
    assert win._class_toggles.box(7).property("class_name") == "Delamination"
    win._show_image(1)
    _settle()
    assert win._class_toggles.class_ids() == [1, 2, 3, 4]
    win._show_image(0)
    _settle()
    assert win._class_toggles.class_ids() == [1, 2, 3, 4, 7]


def test_a_retired_class_is_drawn_in_its_colour_and_can_be_hidden(make_win):
    win = _with_retired(make_win, _HAS_7)
    c = win.canvas
    assert c.class_registry.rgb(7) == (0xB0, 0x5C, 0xFF)

    def colour():
        x, y = c.viewport.image_to_widget(15.5, 15.5)
        return c.grab().toImage().pixelColor(round(x), round(y))
    shown = colour()
    assert shown.blue() > shown.green() and shown.red() > shown.green(), "violet over black"
    win._class_toggles.box(7).click()
    assert 7 in c.hidden_classes
    hidden = colour()
    assert (hidden.red(), hidden.green(), hidden.blue()) == (0, 0, 0)
    win._show_image(1); _settle()                       # no switch for 7 here ...
    win._show_image(0); _settle()
    assert not win._class_toggles.box(7).isChecked(), "... and still hidden back here"


def test_retired_and_unknown_pixels_survive_a_save(make_win):
    win = _with_retired(make_win, {**_HAS_7, 9: (slice(50, 60), slice(10, 20))})
    assert win._class_toggles.class_ids() == [1, 2, 3, 4, 7], "an unknown id gets no switch"
    assert win.canvas.class_registry.rgb(9) == C.UNKNOWN_RGB
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(4)
    _click(win, 150, 150)                               # an edit elsewhere
    assert win._save_all_artifacts(silent=True, async_derived=False)
    back = cv2.imread(str(win.output_dir / mask_store.mask_name(_FILES[0])),
                      cv2.IMREAD_UNCHANGED)
    assert (back[10:20, 10:20] == 7).all() and (back[30:40, 10:20] == 3).all()
    assert (back[50:60, 10:20] == 9).all() and back[150, 150] == 4


def test_the_current_class_being_retired_falls_back_to_spalling(make_win):
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(5)
    win._btn_fill.click()
    retired = {**SEEDED, "classes": [e for e in SEEDED["classes"] if e["classId"] != 5],
               "retired": [e for e in SEEDED["classes"] if e["classId"] == 5]}
    i18n.set_language("zh")
    win._on_class_sync_done(C.parse_classes(retired), "ok")
    assert win.canvas.current_class_id == C.SPALLING_ID
    assert win._class_picker_brush.current_class() == C.SPALLING_ID
    assert win._class_picker_sam.current_class() == C.SPALLING_ID
    assert win.status.currentMessage() == i18n.tr(
        "class_retired_switched", cat="钢筋外露", to="剥落")
    assert win._btn_fill.isChecked() and win.canvas.fill_mode, "still an area class"


def test_an_unconfirmed_selection_for_a_retired_class_is_dropped(make_win):
    from labeling_tool.tests.test_side_panel import _BlockPredictor
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    win._tool_picker.setCurrentIndex(SAM)
    win.canvas.set_sam_predictor(_BlockPredictor())
    win._set_current_class(5)
    win.canvas._sam_add_point(20, 20, 1)
    assert win.canvas.has_sam_preview()
    before = {k: v.copy() for k, v in win.canvas.layers.items()}
    retired = {**SEEDED, "classes": [e for e in SEEDED["classes"] if e["classId"] != 5],
               "retired": [e for e in SEEDED["classes"] if e["classId"] == 5]}
    win._on_class_sync_done(C.parse_classes(retired), "ok")
    assert not win.canvas.has_sam_preview() and win.canvas._sam_points == []
    _key(win, Qt.Key_Return)                            # nothing left to confirm
    assert all(np.array_equal(before[k], win.canvas.layers[k]) for k in before)
    assert 5 not in win.canvas.layers or not win.canvas.layers[5].any()


def test_a_sync_result_waits_for_the_stroke_to_end(make_win, monkeypatch):
    from labeling_tool.ui import main_window as mw
    win = make_win()
    win._apply_class_registry(C.parse_classes(SEEDED), "ok")
    later = []
    monkeypatch.setattr(mw.QTimer, "singleShot", lambda ms, fn: later.append(fn))
    win._set_current_class(5)
    win.canvas._brushing = True
    win._on_class_sync_done(C.parse_classes(LISTING), "ok")
    assert win.canvas.current_class_id == 5 and len(later) == 1
    win.canvas._brushing = False
    later.pop()()
    assert win.class_registry.ids() == [1, 2, 3, 4]
    assert win.canvas.current_class_id == C.SPALLING_ID
