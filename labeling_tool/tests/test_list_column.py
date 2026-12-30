"""The photo list column after the 2026-12-30 feedback: the job line names
the inspection and the photo count (no job id), rows show the photo number
alone, a photo deleted on the server is one red struck-through row, and the
collapse button sits at the middle of the column's right edge."""
import cv2
import numpy as np
import pytest
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QColor, QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMessageBox

from labeling_tool.core import i18n
from labeling_tool.core.window import ui_builder
from labeling_tool.session.focus import PhotoFocus
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])
_FILES = ("stitched_1.jpg", "stitched_2.jpg", "stitched_3.jpg")


def _settle(rounds=10):
    for _ in range(rounds):
        QApplication.processEvents()


@pytest.fixture
def make_win(tmp_path, monkeypatch):
    wins = []

    def make(gone=(), focus=None, name="교량 정기점검"):
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
        monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
        i18n.set_language("ko")
        from labeling_tool.core.sam import sam2_predictor
        monkeypatch.setattr(sam2_predictor, "models_available", lambda: False)
        ws = Workspace(root=tmp_path, session_id=45)
        ws.ensure()
        manifest = Manifest(session_id=45, base="", inspection_name=name)
        for num, fn in enumerate(_FILES, start=1):
            cv2.imwrite(str(ws.origin_dir / fn), np.zeros((8, 8, 3), np.uint8))
            manifest.add(PhotoEntry(filename=fn, timestamp=num, photo_id=num,
                                    report_photo_num=num, px_per_cm=2.0,
                                    server_missing=fn in gone))
        win = ViewerMainWindow(ws, manifest, None, focus=focus)
        wins.append(win)
        win.resize(1400, 900)
        win.show()
        _settle()
        return win

    yield make
    i18n.set_language("ko")
    for win in wins:
        win.close()


# ---------------------------------------------------------------- job line
def test_the_job_line_names_the_inspection_and_the_count_not_the_job(make_win):
    win = make_win()
    assert win._lbl_job_name.full_text() == "교량 정기점검"
    assert win._lbl_job_count.text() == i18n.tr("photo_count", n=3)
    shown = win._lbl_job_name.full_text() + win._lbl_job_count.text()
    assert "45" not in shown

    def left(w):
        return w.mapTo(win, w.rect().topLeft())
    # one line: name, count, "?"
    assert left(win._lbl_job_name).x() < left(win._lbl_job_count).x() < left(win._btn_help).x()
    assert abs(left(win._lbl_job_name).y() - left(win._lbl_job_count).y()) <= 8


def test_a_long_inspection_name_never_hides_the_count(make_win):
    win = make_win(name="아주 긴 점검 이름 " * 12)
    assert win._lbl_job_name.text().endswith("…")
    assert win._lbl_job_count.width() >= win._lbl_job_count.sizeHint().width()


def test_deleted_photos_are_not_counted(make_win):
    win = make_win(gone=(_FILES[1],))
    assert win._lbl_job_count.text() == i18n.tr("photo_count", n=2)


def test_a_range_counts_only_photos_still_on_the_server(make_win):
    win = make_win(gone=(_FILES[0], _FILES[2]),
                   focus=PhotoFocus(1, 2, (_FILES[0], _FILES[1])))
    assert win._lbl_job_count.text() == i18n.tr("photo_count_part", shown=1, total=1)


# ---------------------------------------------------------------- rows
def test_rows_show_the_photo_number_alone(make_win):
    win = make_win(gone=(_FILES[1],))
    assert [win.file_list.item(i).text() for i in range(3)] == ["1", "—", "3"]


def _pixels_near(view, row, colour):
    rect = view.visualRect(view.model().index(row, 0))
    image = view.viewport().grab(rect).toImage().convertToFormat(QImage.Format_RGB32)
    target = QColor(colour)
    return sum(1 for y in range(image.height()) for x in range(image.width())
               if all(abs(a - b) < 30 for a, b in zip(
                   QColor(image.pixel(x, y)).getRgb()[:3], target.getRgb()[:3])))


def test_a_deleted_photo_is_a_red_struck_through_row(make_win):
    win = make_win(gone=(_FILES[1],))
    win.file_list.viewport().repaint()
    _settle()
    assert _pixels_near(win.file_list, 1, "#e05a5a") > 20
    assert _pixels_near(win.file_list, 2, "#e05a5a") == 0
    assert ui_builder.row_look(missing=True, pending=False, selected=False) == (
        ui_builder._DELETE_COLOR, True)
    # the selected row keeps the highlight's white text, still struck through
    assert ui_builder.row_look(missing=True, pending=False, selected=True) == (
        ui_builder._SELECTED_TEXT_COLOR, True)
    assert ui_builder.row_look(missing=False, pending=False, selected=False) == (None, False)


def test_a_deleted_row_carries_no_extra_label(make_win, monkeypatch):
    labels = []
    real = ui_builder.layout_pending_row

    def spy(nm, lm, name, label, width):
        labels.append(label)
        return real(nm, lm, name, label, width)
    monkeypatch.setattr(ui_builder, "layout_pending_row", spy)
    win = make_win(gone=(_FILES[1],))
    win.file_list.viewport().repaint()
    _settle()
    assert labels == []
    assert win.file_list.item(1).toolTip().endswith(i18n.tr("server_missing_tip"))


# ---------------------------------------------------------------- collapse button
def _centre(win, widget):
    return widget.mapTo(win, widget.rect().center())


def test_the_collapse_button_is_at_the_middle_of_the_right_edge(make_win):
    win = make_win()
    column, button = win._list_column, win._btn_list_collapse
    assert button.isVisible()
    middle = _centre(win, column)
    assert abs(_centre(win, button).y() - middle.y()) <= 4
    right = column.mapTo(win, QPoint(column.width(), 0)).x()
    assert right - (button.mapTo(win, QPoint(button.width(), 0)).x()) <= 2
    # right of the list itself, never over a row's trash button
    assert button.mapTo(win, QPoint(0, 0)).x() >= win.file_list.mapTo(
        win, QPoint(win.file_list.width(), 0)).x()


def test_the_expand_button_is_at_the_middle_too(make_win):
    win = make_win()
    win._btn_list_collapse.click()
    _settle()
    button = win._btn_list_expand
    assert button.isVisible() and not win._btn_list_collapse.isVisible()
    assert abs(_centre(win, button).y() - _centre(win, win._list_column).y()) <= 4
    button.click()
    _settle()
    assert win.file_list.isVisible()


def _ink(icon, px=16):
    image = icon.pixmap(px, px).toImage()
    return sum(image.pixelColor(x, y).alpha() for x in range(px) for y in range(px))


def test_the_carets_are_the_filled_ones(make_win):
    from labeling_tool.ui import icons
    win = make_win()
    thin = _ink(icons.icon("chevron-left"))
    for button in (win._btn_list_collapse, win._btn_list_expand):
        assert _ink(button.icon()) > 1.5 * thin, "a filled triangle, not a thin chevron"


def test_dragging_the_splitter_still_resizes_the_list(make_win):
    from PyQt5.QtCore import QEvent, QPointF
    from PyQt5.QtGui import QMouseEvent
    win = make_win()
    handle = win._splitter.handle(1)
    assert handle.isEnabled() and handle.isVisible()

    def send(kind, pos, button, buttons):
        # the handle works from global positions
        QApplication.sendEvent(handle, QMouseEvent(
            kind, QPointF(pos), QPointF(handle.mapToGlobal(pos)), button, buttons,
            Qt.NoModifier))
    start = handle.rect().center()
    end = start + QPoint(60, 0)
    send(QEvent.MouseButtonPress, start, Qt.LeftButton, Qt.LeftButton)
    send(QEvent.MouseMove, end, Qt.NoButton, Qt.LeftButton)
    send(QEvent.MouseButtonRelease, end, Qt.LeftButton, Qt.NoButton)
    _settle()
    assert abs(win._splitter.sizes()[0] - 340) <= 4
    assert win._list_width == win._splitter.sizes()[0]      # and it is remembered
