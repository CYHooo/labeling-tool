"""The right panel after the 2026-12-30 feedback: display and scale above
the tools, one visibility switch per class, a read-only scale, no how-to
text (one tooltip per tool; the "?" dialog explains), and the brush page's
fill switch and "back to the AI result" button."""
import cv2
import numpy as np
import pytest
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QCheckBox, QLabel, QMessageBox

from labeling_tool.core.i18n.key_names import platform_key_names
from labeling_tool.core import classes as C
from labeling_tool.core import i18n
from labeling_tool.core.bbox import save_bboxes
from labeling_tool.session import mask_store, naming
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.derived_mask_worker import wait_for_derived
from labeling_tool.ui.main_window import ViewerMainWindow
from labeling_tool.core.window import ui_builder

_app = QApplication.instance() or QApplication([])
_FILES = [naming.stitched_filename(n) for n in (1, 2, 3)]
VIEW, BRUSH, SAM, BBOX = range(4)
SIZE = 200


def _settle(rounds=10):
    for _ in range(rounds):
        wait_for_derived()
        QApplication.processEvents()


def _ai_mask():
    """The AI result of every photo: a spalling outline and a crack line."""
    mask = np.zeros((SIZE, SIZE), np.uint8)
    mask[40:101, 40] = mask[40:101, 100] = 2
    mask[40, 40:101] = mask[100, 40:101] = 2
    mask[150, 20:180] = 1
    return mask


@pytest.fixture
def make_win(tmp_path, monkeypatch):
    """Three photos: 1 and 2 with a server scale and an AI result, 3 with
    neither. `gone` photos are deleted on the server, `synced` uploaded."""
    wins = []

    def make(gone=(), synced=(), manual_scale=()):
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
        monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
        i18n.set_language("ko")
        from labeling_tool.core.sam import sam2_predictor
        monkeypatch.setattr(sam2_predictor, "models_available", lambda: True)
        ws = Workspace(root=tmp_path, session_id=45)
        ws.ensure()
        manifest = Manifest(session_id=45, base="")
        for num, name in enumerate(_FILES, start=1):
            cv2.imwrite(str(ws.origin_dir / name), np.zeros((SIZE, SIZE, 3), np.uint8))
            if num != 3:
                cv2.imwrite(str(ws.detected_dir / naming.detected_mask_filename(num)),
                            _ai_mask())
            if name in manual_scale:
                save_bboxes(ws.labeling_dir / mask_store.bbox_name(name), name, [],
                            5.0, "manual", scale_points=[(1.0, 1.0), (9.0, 1.0)])
            manifest.add(PhotoEntry(filename=name, timestamp=num, photo_id=num,
                                    report_photo_num=num,
                                    px_per_cm=0.0 if num == 3 else 1.0,
                                    synced=name in synced,
                                    server_missing=name in gone))
        win = ViewerMainWindow(ws, manifest, None)
        wins.append(win)
        win.resize(1400, 900)
        win.show()
        _settle()
        return win

    yield make
    i18n.set_language("ko")
    for win in wins:
        win.close()


def _at(win, x, y):
    wx, wy = win.canvas.viewport.image_to_widget(x + 0.5, y + 0.5)
    return QPoint(round(wx), round(wy))


def _click(win, x, y, button=Qt.LeftButton):
    QTest.mouseClick(win.canvas, button, Qt.NoModifier, _at(win, x, y))
    QApplication.processEvents()


def _key(win, key):
    win.activateWindow()
    QTest.keyClick(win.canvas, key)
    QApplication.processEvents()


def _top(win, widget):
    return widget.mapTo(win, QPoint(0, 0)).y()


# ---------------------------------------------------------------- layout
def test_display_and_scale_sit_above_the_edit_tools(make_win):
    win = make_win()
    for tool in (VIEW, BRUSH, SAM, BBOX):
        win._tool_picker.setCurrentIndex(tool)
        _settle()
        assert _top(win, win._grp_display) < _top(win, win._grp_tools), tool
        assert (_top(win, win._grp_tools)
                == _top(win, win._grp_display) + win._grp_display.height()
                + win._panel_layout.spacing()), tool


def _many_classes():
    return C.ClassRegistry([C.LabelClass(3 + i, f"아주 긴 종류 이름 {i}", "area", "#3C8CFF")
                            for i in range(20)])


@pytest.mark.parametrize("many", [False, True])
def test_the_panel_never_scrolls_at_its_minimum_and_900px(make_win, many):
    win = make_win()
    if many:
        win._apply_class_registry(_many_classes(), "ok")
    side = win._splitter.widget(2)
    assert side.minimumWidth() == ui_builder.PANEL_MIN_WIDTH
    win._splitter.setSizes([280, 10_000, 0])             # the panel at its narrowest
    scroll = win._panel_scroll
    for code in ("ko", "zh", "en"):
        i18n.set_language(code)
        for photo in (0, 2):                             # with and without a server scale
            win._show_image(photo)
            for tool in (VIEW, BRUSH, SAM, BBOX):
                win._tool_picker.setCurrentIndex(tool)
                _settle()
                where = (code, photo, tool)
                assert side.width() == side.minimumWidth(), where
                assert not scroll.verticalScrollBar().isVisible(), where
                assert scroll.widget().minimumSizeHint().width() <= scroll.viewport().width(), where


def test_no_button_text_is_clipped_at_the_narrowest_panel(make_win):
    win = make_win()
    win._splitter.setSizes([280, 10_000, 0])
    for code in ("ko", "zh", "en"):
        i18n.set_language(code)
        win._show_image(2)                               # the measure button shows
        for tool, buttons in ((BRUSH, (win._btn_fill, win._btn_ai_reset, win._btn_undo,
                                       win._btn_redo, win._btn_measure)),
                              (SAM, (win._btn_sam_commit, win._btn_sam_cancel,
                                     win._btn_sam_undo))):
            win._tool_picker.setCurrentIndex(tool)
            _settle()
            for button in buttons:
                assert button.width() >= button.sizeHint().width(), (code, button.text())
        for idx in range(4):
            button = win._tool_picker.button(idx)
            assert button.width() >= button.sizeHint().width(), (code, button.text())
        assert win.btn_upload.width() >= win.btn_upload.sizeHint().width(), code


# ---------------------------------------------------------------- class visibility
def _toggle_names(win):
    return [box.property("class_name") for box in win._class_toggles.boxes()]


def test_one_switch_per_class_then_highlight_and_the_15cm_line(make_win):
    win = make_win()
    toggles = win._class_toggles
    assert toggles.class_ids() == [1, 2]
    assert _toggle_names(win) == [i18n.tr("cat_crack"), i18n.tr("cat_spalling")]
    assert all(box.isChecked() for box in toggles.boxes())       # on by default
    assert win._grp_display.isAncestorOf(toggles)
    for box in (*toggles.boxes(), win._chk_show_highlight, win._chk_show_repair15):
        assert isinstance(box, QCheckBox) and box.isVisible()
    assert _top(win, toggles) < _top(win, win._chk_show_highlight)


def test_the_switches_follow_the_class_registry(make_win):
    win = make_win()
    win._class_toggles.box(2).click()                            # spalling hidden
    registry = C.ClassRegistry([C.LabelClass(7, "백태", "area", "#3C8CFF")])
    win._apply_class_registry(registry, "ok")
    assert win._class_toggles.class_ids() == [1, 2, 7]
    assert _toggle_names(win)[2] == "백태"
    assert win._class_toggles.box(7).isChecked()
    assert not win._class_toggles.box(2).isChecked(), "a rebuild keeps what was hidden"
    win._class_toggles.box(7).click()
    win._apply_class_registry(C.ClassRegistry(), "ok")           # the class is gone
    assert win._class_toggles.class_ids() == [1, 2]
    assert win.canvas.is_class_visible(7), "no switch left to show it again"


def test_class_names_follow_the_language(make_win):
    win = make_win()
    i18n.set_language("en")
    assert _toggle_names(win) == ["Crack", "Spalling"]


def test_a_switch_hides_the_class_on_screen_only(make_win):
    win = make_win()
    win._class_toggles.box(2).click()
    assert not win.canvas.is_class_visible(2) and win.canvas.is_class_visible(1)
    assert not win._edited, "hiding is no edit"
    # what is saved (and so uploaded) still holds the hidden class
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(1)
    _click(win, 10, 10)
    win._on_brush_save()
    saved = cv2.imread(str(win.output_dir / mask_store.mask_name(_FILES[0])),
                       cv2.IMREAD_UNCHANGED)
    assert (saved == 2).sum() == (_ai_mask() == 2).sum()
    assert not win._class_toggles.box(2).isChecked()


@pytest.mark.parametrize("how", ["brush", "erase", "fill", "ai select"])
def test_starting_to_edit_a_hidden_class_shows_it(make_win, how):
    win = make_win()
    box = win._class_toggles.box(2)
    box.click()
    win._set_current_class(2)
    if how == "ai select":
        class Predictor:
            crop_px = SIZE
            def set_image(self, bgr): self.hw = bgr.shape[:2]
            def predict(self, points, labels): return np.full(self.hw, 255, np.uint8)
        win.canvas.set_sam_predictor(Predictor())
        win._tool_picker.setCurrentIndex(SAM)
        _click(win, 120, 20)
    else:
        win._tool_picker.setCurrentIndex(BRUSH)
        if how == "fill":
            win._btn_fill.click()
        _click(win, 70, 70, Qt.RightButton if how == "erase" else Qt.LeftButton)
    assert box.isChecked() and win.canvas.is_class_visible(2)


def test_hidden_classes_stay_hidden_on_the_next_photo(make_win):
    win = make_win()
    win._class_toggles.box(1).click()
    win.go_next()
    _settle()
    assert not win.canvas.is_class_visible(1)
    assert not win._class_toggles.box(1).isChecked()


# ---------------------------------------------------------------- scale
def test_the_scale_is_shown_and_cannot_be_changed_with_a_server_scale(make_win):
    win = make_win()
    assert win._lbl_scale.text() == i18n.tr("lbl_scale", scale="10.0000")
    assert isinstance(win._lbl_scale, QLabel)
    assert not win._btn_measure.isVisible()


def test_manual_measuring_is_offered_only_without_a_server_scale(make_win):
    win = make_win()
    win._show_image(2)
    _settle()
    assert win._btn_measure.isVisible() and win._btn_measure.isEnabled()
    win._btn_measure.click()
    assert win.canvas.measure_mode
    win._show_image(0)                                   # measuring ends with the button
    _settle()
    assert not win._btn_measure.isVisible()
    assert not win._btn_measure.isChecked() and not win.canvas.measure_mode


def test_a_value_measured_earlier_stays_in_effect_and_amber(make_win):
    win = make_win(manual_scale=(_FILES[0],))
    assert win.current_scale == 5.0 and win.current_scale_source == "manual"
    assert win._lbl_scale.property("manual") is True
    assert win._lbl_scale.toolTip() == i18n.tr("scale_manual_tip")
    assert not win._btn_measure.isVisible(), "the server has a scale: no re-measuring"


# ---------------------------------------------------------------- no how-to text
def test_tool_pages_have_no_heading_and_no_how_to(make_win):
    win = make_win()
    assert not hasattr(win, "_tool_texts")
    for tool in (VIEW, BRUSH, SAM, BBOX):
        win._tool_picker.setCurrentIndex(tool)
        _settle()
        page = win._tool_picker.current_page()
        labels = [lbl.text() for lbl in page.findChildren(QLabel) if lbl.isVisible()]
        # only the field names of the options are left
        assert set(labels) <= {i18n.tr("lbl_class"), i18n.tr("lbl_brush_size")}, tool
    assert win._tool_picker._pages[VIEW].sizeHint().height() == 0
    assert win._tool_picker._pages[BBOX].sizeHint().height() == 0


def test_each_tool_button_has_one_short_tooltip(make_win):
    win = make_win()
    for code in ("ko", "zh", "en"):
        i18n.set_language(code)
        tips = [win._tool_picker.toolToolTip(i) for i in range(4)]
        assert tips == [i18n.tr("tool_view_tip"), i18n.tr("tool_brush_tip", shortcut="B"),
                        i18n.tr("tool_sam_tip"), i18n.tr("tool_bbox_tip", shortcut="X")]
        assert all(tip and "\n" not in tip and len(tip) <= 60 for tip in tips), code


def test_the_status_bar_gives_no_instructions(make_win):
    win = make_win()
    win._show_image(2)
    for start in (lambda: win._tool_picker.setCurrentIndex(SAM),
                  lambda: win._btn_measure.click()):
        win.status.showMessage("marker")
        start()
        assert win.status.currentMessage() == "marker"


# ---------------------------------------------------------------- names
def test_the_buttons_carry_the_new_names(make_win):
    win = make_win()
    assert win.btn_upload.text() == "저장 및 업로드"
    assert win.btn_save.text() == "임시 저장"
    assert win._tool_picker.toolText(SAM) == "AI 자동 선택"
    assert win._btn_ai_reset.text() == "AI 결과로 되돌리기"
    assert win._btn_fill.text() == "채우기"
    assert win._class_picker_brush.label.text() == "종류"
    assert not hasattr(win, "_btn_brush_reset")


def test_no_gpu_option_anywhere_in_the_window(make_win):
    win = make_win()
    from PyQt5.QtWidgets import QAbstractButton, QComboBox
    texts = [w.text() for w in win.findChildren(QAbstractButton)]
    texts += [c.itemText(i) for c in win.findChildren(QComboBox) for i in range(c.count())]
    assert not any("GPU" in t or "CPU" in t for t in texts)


# ---------------------------------------------------------------- help
def _plain(label):
    from PyQt5.QtGui import QTextDocument
    doc = QTextDocument()
    doc.setHtml(label.text())
    return doc.toPlainText()


def test_the_help_dialog_explains_every_tool_in_a_larger_font(make_win):
    win = make_win()
    win._show_help()
    try:
        _settle()
        text = _plain(win._lbl_hint)
        for word in ("채우기 (G)", "AI 자동 선택", "AI 결과로 되돌리기", "종류", "임시 저장",
                     "보수 구역 (X)", "브러시 (B)", "Ctrl+Z", "Enter", "Esc", "Del"):
            assert platform_key_names(word) in text, word
        assert "SAM" not in text and "카테고리" not in text
        assert win._lbl_hint.fontInfo().pixelSize() >= 13          # it was 10
        # the bottom line still says what the AI selection computes on
        assert win._lbl_sam_device.text().startswith("AI 자동 선택: ")
        assert win._lbl_sam_device.isVisible()
    finally:
        win._help_dialog.close()


def test_the_help_is_a_table_of_topics_not_padded_text():
    from labeling_tool.core.window.ui_builder import help_table_html
    html = help_table_html("브러시 (B)\t그리기 <왼쪽>\n\t지우기\n화면\t이동")
    assert html.count("<tr>") == 2, "a line without a topic continues the row above"
    assert "그리기 &lt;왼쪽&gt;<br>지우기" in html
    for code in ("ko", "zh", "en"):
        rows = i18n.TRANSLATIONS[code]["hint_text"].split("\n")
        assert all(row.count("\t") == 1 for row in rows), code
        assert rows[0].split("\t")[0], code


def test_the_help_dialog_shows_every_line_in_every_language(make_win):
    win = make_win()
    for code in ("ko", "zh", "en"):
        i18n.set_language(code)
        win._show_help()
        _settle()
        try:
            dialog, label = win._help_dialog, win._lbl_hint
            dialog.adjustSize()
            _settle()
            assert dialog.width() <= 1000 and dialog.height() <= 700, (code, dialog.size())
            # nothing wrapped or cut: the label has the size its text asks for
            assert label.width() >= label.sizeHint().width(), code
            assert label.height() >= label.sizeHint().height(), code
            lines = i18n.tr("hint_text").split("\n")
            assert all(line.split("\t")[1] in _plain(label) for line in lines), code
        finally:
            win._help_dialog.close()


# ---------------------------------------------------------------- back to the AI result
def _layers(win):
    return {cid: m.copy() for cid, m in win.canvas.layers.items()}


def _is_ai(win):
    ai = _ai_mask()
    return all(np.array_equal(layer > 0, ai == cid) for cid, layer in win.canvas.layers.items())


def test_back_to_the_ai_result_is_one_undoable_edit(make_win):
    win = make_win()
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(2)
    _click(win, 20, 20)
    win._on_brush_save()                                 # a saved edit, in Labeling/
    _click(win, 180, 20)                                 # and an unsaved one
    edited = _layers(win)
    assert not _is_ai(win)
    win._btn_ai_reset.click()
    assert _is_ai(win)
    assert win._edited.get(_FILES[0]), "it counts as an edit"
    assert win.status.currentMessage() == i18n.tr("ai_reset_done")
    win._on_undo()
    assert all(np.array_equal(edited[k], win.canvas.layers[k]) for k in edited)
    win._on_undo()                                       # the stroke before it
    assert not win.canvas.layers[2][20, 180]
    win._on_redo(); win._on_redo()
    assert _is_ai(win)


def test_back_to_the_ai_result_refits_the_repair_areas(make_win):
    win = make_win()
    fitted = len(win.canvas.bbox_interaction.boxes)      # to the AI result
    assert fitted
    win.canvas.layers[2][5:15, 150:190] = 255            # one more damage
    win._on_mask_edited()
    win._on_brush_save()
    _settle()
    assert len(win.canvas.bbox_interaction.boxes) == fitted + 1
    win._btn_ai_reset.click()
    assert _FILES[0] in win._refit_wanted
    win._on_brush_save()
    _settle()
    assert len(win.canvas.bbox_interaction.boxes) == fitted
    from labeling_tool.core.bbox import load_bboxes
    assert len(load_bboxes(win.output_dir / mask_store.bbox_name(_FILES[0]))) == fitted


def test_an_uploaded_photo_put_back_is_pending_again_once_saved(make_win):
    win = make_win(synced=(_FILES[0],))
    # uploaded with an edit: Labeling/ differs from the AI result
    edited = _ai_mask(); edited[10:20, 10:20] = 2
    cv2.imwrite(str(win.output_dir / mask_store.mask_name(_FILES[0])), edited)
    win.current_idx = -1
    win._show_image(0)
    _settle()
    assert win._list_item_mark(_FILES[0]) == "uploaded"
    win._btn_ai_reset.click()
    win._on_brush_save()
    assert win._list_item_mark(_FILES[0]) == "pending"
    assert not win._manifest.get(_FILES[0]).synced
    assert win.file_list.item(0).data(Qt.UserRole + 2) == "pending"


def test_no_way_back_without_an_ai_result_or_on_a_deleted_photo(make_win):
    win = make_win(gone=(_FILES[1],))
    win._tool_picker.setCurrentIndex(BRUSH)
    assert win._btn_ai_reset.isEnabled()
    win._show_image(2)                                   # no AI result
    _settle()
    assert not win._btn_ai_reset.isEnabled()
    win._show_image(1)                                   # deleted on the server
    _settle()
    before = _layers(win)
    win._on_ai_reset()
    assert all(np.array_equal(before[k], win.canvas.layers[k]) for k in before)
    assert not win._edited
    win._show_image(0)
    _settle()
    assert win._btn_ai_reset.isEnabled()


def test_putting_back_an_untouched_photo_changes_nothing(make_win):
    win = make_win()
    win._btn_ai_reset.click()
    assert not win._edited and not win.canvas.can_undo()
    assert win.status.currentMessage() == i18n.tr("ai_reset_same")


# ---------------------------------------------------------------- fill
def test_g_is_free_for_the_fill_switch():
    import inspect
    from labeling_tool.core.window import shortcuts
    source = inspect.getsource(shortcuts.register_shortcuts)
    assert source.count('QKeySequence("G")') == 1


def test_the_fill_switch_fills_a_closed_region_with_the_current_area_class(make_win):
    win = make_win()
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(2)
    assert win._btn_fill.isCheckable() and win._btn_fill.isEnabled()
    assert win._btn_fill.toolTip() == i18n.tr("fill_tip", shortcut="G")
    win._btn_fill.click()
    assert win.canvas.fill_mode
    _click(win, 70, 70)                                  # inside the AI outline
    assert (win.canvas.layers[2][40:101, 40:101] == 255).all()
    assert win._edited.get(_FILES[0])
    win._on_undo()
    assert not win.canvas.layers[2][70, 70]
    assert win._btn_fill.isChecked(), "the switch stays on for the next region"


def test_an_open_region_is_refused_in_one_status_line(make_win):
    win = make_win()
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(2)
    win._btn_fill.click()
    before = _layers(win)
    _click(win, 10, 10)                                  # outside every outline
    assert all(np.array_equal(before[k], win.canvas.layers[k]) for k in before)
    assert win.status.currentMessage() == i18n.tr("fill_not_closed")
    assert not win._edited


def test_g_toggles_the_fill_switch_and_enters_the_brush(make_win):
    win = make_win()
    win._set_current_class(2)
    assert win._tool_picker.currentIndex() == VIEW
    _key(win, Qt.Key_G)
    assert win._tool_picker.currentIndex() == BRUSH and win.canvas.brush_mode
    assert win._btn_fill.isChecked() and win.canvas.fill_mode
    _key(win, Qt.Key_G)
    assert not win._btn_fill.isChecked() and not win.canvas.fill_mode
    assert win.canvas.brush_mode, "back to drawing, still the brush"


def test_the_crack_cannot_be_filled(make_win):
    win = make_win()
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(1)
    assert not win._btn_fill.isEnabled()
    _key(win, Qt.Key_G)
    assert not win.canvas.fill_mode
    assert win.status.currentMessage() == i18n.tr("fill_area_only")


def test_the_fill_switch_ends_with_the_class_the_tool_or_the_photo(make_win):
    win = make_win()
    win._tool_picker.setCurrentIndex(BRUSH)

    def on():
        win._tool_picker.setCurrentIndex(BRUSH)
        win._set_current_class(2)
        if not win._btn_fill.isChecked():
            win._btn_fill.click()
        assert win.canvas.fill_mode
    on()
    win._set_current_class(1)                            # to the crack
    assert not win._btn_fill.isChecked() and not win.canvas.fill_mode
    on()
    _key(win, Qt.Key_1)                                  # by its number key too
    assert not win.canvas.fill_mode
    on()
    win._tool_picker.setCurrentIndex(SAM)                # another tool
    assert not win._btn_fill.isChecked() and not win.canvas.fill_mode
    on()
    _key(win, Qt.Key_B)                                  # the brush switched off
    assert not win.canvas.fill_mode
    on()
    win.go_next()                                        # another photo
    assert not win._btn_fill.isChecked() and not win.canvas.fill_mode
    assert win.canvas.brush_mode, "the brush itself stays chosen"


def test_another_area_class_keeps_the_fill_switch(make_win):
    win = make_win()
    win._apply_class_registry(C.ClassRegistry(
        [C.LabelClass(3, "백태", "area", "#3C8CFF")]), "ok")
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(2)
    win._btn_fill.click()
    win._set_current_class(3)
    assert win._btn_fill.isChecked() and win.canvas.fill_mode
    _click(win, 70, 70)
    assert win.canvas.layers[3][70, 70] and not win.canvas.layers[2][70, 70]


def test_shortcuts_work_while_the_brush_size_box_has_focus(make_win):
    win = make_win()
    win._tool_picker.setCurrentIndex(BRUSH)
    win._set_current_class(2)
    _settle()
    win.activateWindow()
    box = win._spn_brush_size
    box.setFocus()
    QApplication.processEvents()
    target = QApplication.focusWidget() or box
    QTest.keyClick(target, Qt.Key_G)
    QApplication.processEvents()
    assert win._btn_fill.isChecked(), "G reaches the window from the size box"
    assert box.value() == box.value() and "g" not in box.text().lower()
    QTest.keyClick(target, Qt.Key_G)
    QTest.keyClick(target, Qt.Key_D)
    QApplication.processEvents()
    assert not win._btn_fill.isChecked() and win.current_idx == 1


def test_fill_does_nothing_on_a_deleted_photo(make_win):
    win = make_win(gone=(_FILES[0],))
    before = _layers(win)
    _key(win, Qt.Key_G)
    assert not win.canvas.fill_mode and not win.canvas.brush_mode
    _click(win, 70, 70)
    assert all(np.array_equal(before[k], win.canvas.layers[k]) for k in before)


# ---------------------------------------------------------------- icon and text
def test_every_text_button_of_the_window_keeps_the_icon_gap(make_win):
    from PyQt5.QtWidgets import QPushButton
    from labeling_tool.ui import icons
    win = make_win()
    win._show_help()
    try:
        buttons = win.findChildren(QPushButton) + win._help_dialog.findChildren(QPushButton)
        with_both = [b for b in buttons if b.text() and not b.icon().isNull()]
        assert len(with_both) >= 18
        for button in with_both:
            assert button.iconSize() == icons.TEXT_ICON_SIZE, button.text()
        # icon-only buttons keep the plain, centred icon
        for button in (win.btn_prev, win.btn_next):
            assert button.iconSize() != icons.TEXT_ICON_SIZE
        # the chosen tool's icon is still redrawn white on every change
        for tool in (BRUSH, VIEW):
            win._tool_picker.setCurrentIndex(tool)
            assert win._tool_picker.button(tool).iconSize() == icons.TEXT_ICON_SIZE
    finally:
        win._help_dialog.close()
