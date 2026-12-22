"""The labeling window has no folder or language controls (the photos come
from the server; the language is switched on the sign-in / jobs screens),
and its image list shows "<job>-<photo>" ids. The one-line job info is
covered in test_side_panel.py."""
import cv2
import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QComboBox, QMessageBox, QPushButton

from labeling_tool.core import i18n
from labeling_tool.core.window import ui_builder
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])

_FILES = ("stitched_100.jpg", "stitched_200.jpg", "stitched_300.jpg")


def _make_window(tmp_path, monkeypatch, *, inspection_name: str | None = "교량 정기점검",
                 files=_FILES, manifest_files=_FILES):
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
    i18n.set_language("ko")
    ws = Workspace(root=tmp_path, session_id=45)
    ws.origin_dir.mkdir(parents=True)
    for name in files:
        cv2.imwrite(str(ws.origin_dir / name), np.zeros((8, 8, 3), np.uint8))
    manifest = Manifest(session_id=45, base="", inspection_name=inspection_name)
    for num, name in enumerate(manifest_files, start=1):
        manifest.add(PhotoEntry(filename=name, timestamp=num, photo_id=500 + num,
                                report_photo_num=num, px_per_cm=1.0))
    return ViewerMainWindow(ws, manifest, None)


def test_no_folder_pickers_or_language_selector(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        # the only drop-downs are the class pickers' (no language selector)
        pickers = {win._class_picker_brush.combo, win._class_picker_sam.combo}
        assert set(win.findChildren(QComboBox)) == pickers
        assert not hasattr(win, "_cmb_lang")
        assert not hasattr(win, "_btn_select_origin")
        assert not hasattr(win, "_btn_select_detected")
        texts = [b.text() for b in win.findChildren(QPushButton)]
        assert not any("Origin" in t or "Detected" in t for t in texts)
    finally:
        win.close()


def test_list_items_show_job_and_photo_number_then_file_name(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        rows = [win.file_list.item(i) for i in range(win.file_list.count())]
        assert [r.text() for r in rows] == ["45-1", "45-2", "45-3"]
        assert [r.data(ui_builder.SECONDARY_TEXT_ROLE) for r in rows] == list(_FILES)
        assert [r.toolTip() for r in rows] == list(_FILES)
    finally:
        win.close()


def test_a_file_missing_from_the_manifest_is_listed_by_name(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch, manifest_files=_FILES[:2])
    try:
        last = win.file_list.item(2)
        assert last.text() == "stitched_300.jpg"
        assert not last.data(ui_builder.SECONDARY_TEXT_ROLE)
    finally:
        win.close()


def test_selecting_a_row_still_opens_that_file(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        win.file_list.setCurrentRow(2)
        assert win.image_files[win.current_idx] == "stitched_300.jpg"
        win.go_prev()
        assert win.file_list.currentItem().text() == "45-2"
        assert win.image_files[win.current_idx] == "stitched_200.jpg"
    finally:
        win.close()


def _paint_row(view, row, selected):
    """Paint one row through the list's delegate and return the image."""
    from PyQt5.QtGui import QImage, QPainter
    from PyQt5.QtWidgets import QStyle
    index = view.model().index(row, 0)
    option = view.viewOptions()
    option.rect = view.visualRect(index).translated(0, -view.visualRect(index).top())
    if selected:
        option.state |= QStyle.State_Selected
    image = QImage(option.rect.width(), option.rect.height(), QImage.Format_RGB32)
    image.fill(0)
    painter = QPainter(image)
    try:
        view.itemDelegate().paint(painter, option, index)
    finally:
        painter.end()
    return image


def _has_pixel(image, predicate, width):
    from PyQt5.QtGui import QColor
    return any(predicate(QColor(image.pixel(x, y)))
               for x in range(min(width, image.width()))
               for y in range(image.height()))


def test_the_id_is_painted_in_its_status_colour_and_white_when_selected(tmp_path, monkeypatch):
    from PyQt5.QtGui import QBrush, QColor
    win = _make_window(tmp_path, monkeypatch)
    try:
        view = win.file_list
        assert isinstance(view.itemDelegate(), ui_builder.TwoPartItemDelegate)
        view.item(1).setForeground(QBrush(QColor(120, 220, 120)))     # "labeled"
        id_width = 60                                                  # "45-2" + margin

        def green(c):
            return c.green() > 180 and c.red() < 160 and c.blue() < 160

        def white(c):
            return min(c.red(), c.green(), c.blue()) > 235

        plain = _paint_row(view, 1, selected=False)
        assert _has_pixel(plain, green, id_width)
        selected = _paint_row(view, 1, selected=True)
        assert _has_pixel(selected, white, id_width)
        assert not _has_pixel(selected, green, id_width)
    finally:
        win.close()


def test_painting_a_row_leaves_the_shared_option_font_alone(tmp_path, monkeypatch):
    # The list view reuses one style option for every row of a paint pass;
    # shrinking its font in place made each later row smaller than the last.
    from PyQt5.QtGui import QImage, QPainter
    win = _make_window(tmp_path, monkeypatch)
    try:
        view = win.file_list
        option = view.viewOptions()
        before = option.font.pointSizeF()
        image = QImage(400, 40, QImage.Format_ARGB32)
        painter = QPainter(image)
        try:
            for row in range(view.count()):
                option.rect = view.visualRect(view.model().index(row, 0))
                view.itemDelegate().paint(painter, option, view.model().index(row, 0))
        finally:
            painter.end()
        assert option.font.pointSizeF() == before
    finally:
        win.close()


def test_file_names_start_in_one_column(tmp_path, monkeypatch):
    files = tuple(f"stitched_{n:03d}.jpg" for n in range(1, 12))   # 45-1 … 45-11
    win = _make_window(tmp_path, monkeypatch, files=files, manifest_files=files)
    try:
        from PyQt5.QtGui import QFontMetrics
        metrics = QFontMetrics(win.file_list.font())
        # not simply "45-11": in the macOS font a 1 is narrower than a 0
        ids = [win.file_list.item(i).text() for i in range(win.file_list.count())]
        assert "45-11" in ids
        widest = max(map(metrics.horizontalAdvance, ids + [win._list_header.labels()[0]]))
        assert win.file_list.itemDelegate()._primary_width == widest
    finally:
        win.close()


def test_each_row_carries_its_full_file_name_as_tooltip(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        for row, name in enumerate(_FILES):
            assert win.file_list.item(row).data(Qt.ToolTipRole) == name
    finally:
        win.close()


def test_file_names_are_elided_on_the_left_keeping_the_number(tmp_path, monkeypatch):
    from PyQt5.QtGui import QFontMetrics
    win = _make_window(tmp_path, monkeypatch)
    try:
        metrics = QFontMetrics(win.file_list.font())
        name = "stitched_20260101_104.jpg"
        shown = ui_builder.elide_file_name(metrics, name, metrics.horizontalAdvance("…hed_104.jpg") + 1)
        assert shown.startswith("…") and shown.endswith("_104.jpg")
        assert ui_builder.elide_file_name(metrics, name, 10_000) == name
    finally:
        win.close()


def test_a_narrow_pending_row_keeps_the_whole_delete_label(tmp_path, monkeypatch):
    # At the list column's default width the struck-through name has no
    # room left: it is dropped instead of pushing "삭제 예정" under the trash
    # button.
    from PyQt5.QtGui import QFontMetrics
    win = _make_window(tmp_path, monkeypatch)
    try:
        metrics = QFontMetrics(win.file_list.font())
        label = i18n.tr("photo_deleting_label")
        label_w = metrics.horizontalAdvance(label)
        name, label_x = ui_builder.layout_pending_row(
            metrics, metrics, "stitched_104.jpg", label, label_w + 12)
        assert name == "" and label_x == 0
        name, label_x = ui_builder.layout_pending_row(
            metrics, metrics, "stitched_104.jpg", label, 10_000)
        assert name == "stitched_104.jpg"
        assert label_x == metrics.horizontalAdvance(name) + ui_builder._PART_GAP
    finally:
        win.close()
