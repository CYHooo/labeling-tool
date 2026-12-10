"""Real-time photo delete (API v1.0.17): an account allowed to delete gets a
trash button per row; a confirmed click deletes that photo on the server at
once, and only a delete the server confirms removes the local files."""
import cv2
import numpy as np
import pytest
from PyQt5.QtWidgets import QApplication, QMessageBox

from labeling_tool import auth
from labeling_tool.api.errors import ViewerApiError
from labeling_tool.core import i18n
from labeling_tool.core.window import ui_builder
from labeling_tool.session.manifest import Manifest, PhotoEntry
from labeling_tool.session.workspace import Workspace
from labeling_tool.ui.main_window import ViewerMainWindow

_app = QApplication.instance() or QApplication([])

_FILES = ("stitched_1.jpg", "stitched_2.jpg", "stitched_3.jpg")
BASE = "https://srv.example.com"


class _Client:
    base_url = BASE

    def __init__(self, answer=None):
        # answer: a register response dict, or an exception to raise
        self.answer = answer if answer is not None else "confirm"
        self.deletes = []

    def delete_photos(self, *, session_id, timestamps, edit_batch_id, bearer_token):
        self.deletes.append((session_id, list(timestamps), bearer_token))
        if isinstance(self.answer, BaseException):
            raise self.answer
        if self.answer == "confirm":
            return {"status": "saved", "deleted": list(timestamps)}
        return self.answer


def _user(delete=True, server=BASE, token="t0k"):
    return auth.User("kim", can_delete_photos=delete, token=token, server=server)


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda _parent, title, text, *a, **k: shown.append((title, text)))
    monkeypatch.setattr(QMessageBox, "critical",
                        lambda _parent, title, text, *a, **k: shown.append((title, text)))
    return shown


@pytest.fixture
def refreshes(monkeypatch):
    started = []
    monkeypatch.setattr(ViewerMainWindow, "_start_photo_refresh",
                        lambda self: started.append(1))
    monkeypatch.setattr(ViewerMainWindow, "_start_class_sync", lambda self: None)
    return started


def _window(tmp_path, monkeypatch, client=None, user=None):
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path / "settings")
    i18n.set_language("ko")
    from labeling_tool.core.sam import predictor as sam_predictor
    monkeypatch.setattr(sam_predictor.MobileSamPredictor, "try_load",
                        classmethod(lambda cls: None))
    ws = Workspace(root=tmp_path, session_id=45)
    ws.ensure()
    manifest = Manifest(session_id=45, base=BASE)
    for num, name in enumerate(_FILES, start=1):
        cv2.imwrite(str(ws.origin_dir / name), np.zeros((8, 8, 3), np.uint8))
        manifest.add(PhotoEntry(filename=name, timestamp=num, photo_id=num,
                                report_photo_num=num, px_per_cm=2.0))
    manifest.save(ws.manifest_path)
    win = ViewerMainWindow(ws, manifest, client, user=user)
    win.resize(1400, 900)
    win.show()
    QApplication.processEvents()
    return win


def _answer(monkeypatch, yes=True):
    asked = []

    def ask(self, label, edits_lost):
        asked.append((label, edits_lost))
        return yes
    monkeypatch.setattr(ViewerMainWindow, "_ask_delete_photo", ask)
    return asked


def _finish(win):
    worker = win._delete_worker
    if worker is not None:
        assert worker.wait(5000)
    for _ in range(10):
        QApplication.processEvents()


# ---------------------------------------------------------------- who sees the button
def test_an_account_allowed_to_delete_gets_the_trash_column(tmp_path, monkeypatch, refreshes):
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        delegate = win.file_list.itemDelegate()
        assert delegate.delete_width > 0
        assert delegate.receivers(delegate.delete_clicked) == 1
    finally:
        win.close()


@pytest.mark.parametrize("client,user", [
    (_Client(), _user(delete=False)),             # no permission
    (_Client(), _user(server="https://other")),   # token of another server
    (_Client(), _user(token=None)),               # local sign-in
    (_Client(), None),
    (None, _user()),                              # offline
])
def test_no_trash_column_otherwise(tmp_path, monkeypatch, refreshes, client, user):
    win = _window(tmp_path, monkeypatch, client, user)
    try:
        assert win.file_list.itemDelegate().delete_width == 0
    finally:
        win.close()


# ---------------------------------------------------------------- deleting
def test_cancel_sends_nothing(tmp_path, monkeypatch, refreshes):
    client = _Client()
    asked = _answer(monkeypatch, yes=False)
    win = _window(tmp_path, monkeypatch, client, _user())
    try:
        win._on_delete_clicked(1)
        assert asked == [("45-2 stitched_2.jpg", False)]
        assert client.deletes == [] and win._delete_worker is None
        assert len(win.image_files) == 3
    finally:
        win.close()


def test_a_confirmed_delete_goes_to_the_server_and_off_this_pc(
        tmp_path, monkeypatch, refreshes, warnings):
    client = _Client()
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, client, _user())
    try:
        win._on_delete_clicked(1)
        assert win.file_list.item(1).data(ui_builder.DELETE_PENDING_ROLE)
        assert not win.btn_upload.isEnabled()          # no upload while deleting
        _finish(win)
        assert client.deletes == [(45, [2], "t0k")]
        assert win.image_files == ["stitched_1.jpg", "stitched_3.jpg"]
        assert not (win._ws.origin_dir / "stitched_2.jpg").exists()
        assert "stitched_2.jpg" not in Manifest.load(win._ws.manifest_path).photos
        assert win.status.currentMessage() == i18n.tr(
            "photo_deleted_status", photo="45-2 stitched_2.jpg")
        assert refreshes == [1, 1]          # on opening, then: the server renumbered
        assert win.btn_upload.isEnabled() and warnings == []
    finally:
        win.close()


def test_deleting_the_photo_on_screen_shows_the_next_one(tmp_path, monkeypatch, refreshes):
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win.file_list.setCurrentRow(1)
        QApplication.processEvents()
        win._on_delete_clicked(1)
        _finish(win)
        assert win.image_files[win.current_idx] == "stitched_3.jpg"
    finally:
        win.close()


def test_unsaved_edits_on_screen_are_mentioned(tmp_path, monkeypatch, refreshes):
    asked = _answer(monkeypatch, yes=False)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win.file_list.setCurrentRow(0)
        QApplication.processEvents()
        win._edited["stitched_1.jpg"] = True
        win._on_delete_clicked(0)
        win._on_delete_clicked(2)                       # not on screen
        assert [edits for _label, edits in asked] == [True, False]
    finally:
        win.close()


@pytest.mark.parametrize("answer", [
    {"status": "saved", "deleted": []},
    {"status": "saved", "deleted": [99]},                # another photo
])
def test_a_delete_the_server_does_not_confirm_removes_nothing(
        tmp_path, monkeypatch, refreshes, warnings, answer):
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(answer), _user())
    try:
        win._on_delete_clicked(1)
        _finish(win)
        assert len(win.image_files) == 3
        assert (win._ws.origin_dir / "stitched_2.jpg").exists()
        assert warnings == [(i18n.tr("photo_delete_failed_title"),
                             i18n.tr("photo_delete_not_confirmed"))]
        assert not win.file_list.item(1).data(ui_builder.DELETE_PENDING_ROLE)
    finally:
        win.close()


def test_a_photo_already_gone_counts_as_deleted(tmp_path, monkeypatch, refreshes):
    _answer(monkeypatch)
    answer = {"status": "saved", "deleted": [],
              "skipped": [{"kind": "deletes", "timestamp": 2,
                           "reason": "PHOTO_NOT_FOUND"}]}
    win = _window(tmp_path, monkeypatch, _Client(answer), _user())
    try:
        win._on_delete_clicked(1)
        _finish(win)
        assert "stitched_2.jpg" not in win.image_files
    finally:
        win.close()


# ---------------------------------------------------------------- refusals: plain text
def test_no_permission_shows_plain_text_and_drops_the_buttons(
        tmp_path, monkeypatch, refreshes, warnings):
    _answer(monkeypatch)
    err = ViewerApiError("FORBIDDEN", "raw server text", 403,
                         {"reason": "NO_DELETE_PERMISSION"})
    win = _window(tmp_path, monkeypatch, _Client(err), _user())
    try:
        win._on_delete_clicked(1)
        _finish(win)
        assert warnings == [(i18n.tr("photo_delete_failed_title"),
                             i18n.tr("err_no_delete_permission"))]
        assert "raw server text" not in warnings[0][1]
        assert win.file_list.itemDelegate().delete_width == 0
        assert len(win.image_files) == 3
    finally:
        win.close()


def test_an_expired_sign_in_asks_to_log_in_again(tmp_path, monkeypatch, refreshes, warnings):
    _answer(monkeypatch)
    err = ViewerApiError("UNAUTHORIZED", "token expired", 401)
    win = _window(tmp_path, monkeypatch, _Client(err), _user())
    try:
        win._on_delete_clicked(1)
        _finish(win)
        assert warnings[0][1] == i18n.tr("err_session_expired")
        assert win.file_list.itemDelegate().delete_width > 0   # re-login fixes it
    finally:
        win.close()


def test_a_network_error_keeps_the_photo(tmp_path, monkeypatch, refreshes, warnings):
    import requests
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(requests.ConnectionError("down")), _user())
    try:
        win._on_delete_clicked(1)
        _finish(win)
        assert warnings[0][1] == i18n.tr("err_network")
        assert len(win.image_files) == 3
    finally:
        win.close()


# ---------------------------------------------------------------- one thing at a time
def test_no_delete_during_an_upload(tmp_path, monkeypatch, refreshes):
    asked = _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win._upload_worker = object()
        win._on_delete_clicked(1)
        assert asked == []
        assert win.status.currentMessage() == i18n.tr("photo_delete_busy")
    finally:
        win._upload_worker = None
        win.close()


def test_no_upload_and_no_close_while_deleting(tmp_path, monkeypatch, refreshes, close_prompts):
    from labeling_tool.ui import main_window as mw
    started = []
    # a missing guard must fail here, not open a real (modal) box
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: started.append("box"))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: started.append("box"))
    monkeypatch.setattr(mw, "UploadWorker", lambda *a, **k: started.append("upload"))
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win._delete_worker = object()
        win._on_upload()
        assert started == []
        assert win.status.currentMessage() == i18n.tr("photo_delete_busy")
        win.close()
        assert win.isVisible()
        assert close_prompts[-1] == ("busy", ("close_delete_running_title",
                                              "close_delete_running_msg"))
    finally:
        win._delete_worker = None
        win.close()


def test_a_photo_gone_from_the_server_has_no_delete(tmp_path, monkeypatch, refreshes):
    asked = _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win._manifest.get("stitched_2.jpg").server_missing = True
        win._refresh_list_colors()
        assert win.file_list.item(1).text() == "45-—"
        win._on_delete_clicked(1)
        assert asked == []
    finally:
        win.close()


def test_an_upload_error_shows_plain_text(tmp_path, monkeypatch, refreshes, warnings):
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win._on_upload_error(ViewerApiError("UNAUTHORIZED", "bad key", 401))
        assert warnings == [(i18n.tr("vmw_upload_failed"), i18n.tr("err_api_key"))]
    finally:
        win.close()


def test_a_second_delete_waits_for_the_first(tmp_path, monkeypatch, refreshes):
    asked = _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win._delete_worker = object()
        win._on_delete_clicked(2)
        assert asked == []
        assert win.status.currentMessage() == i18n.tr("photo_delete_busy")
    finally:
        win._delete_worker = None
        win.close()


def _press_trash(win, row):
    """A real left press on the trash area of `row`, through the delegate."""
    from PyQt5.QtCore import QEvent, QPoint, Qt
    from PyQt5.QtGui import QMouseEvent
    delegate = win.file_list.itemDelegate()
    index = win.file_list.model().index(row, 0)
    option = win.file_list.viewOptions()
    option.rect = win.file_list.visualRect(index)
    option.widget = win.file_list
    pos = QPoint(option.rect.right() - delegate.delete_width // 2, option.rect.center().y())
    event = QMouseEvent(QEvent.MouseButtonPress, pos, Qt.LeftButton, Qt.LeftButton,
                        Qt.NoModifier)
    clicked = []
    delegate.delete_clicked.connect(clicked.append)
    try:
        delegate.editorEvent(event, win.file_list.model(), option, index)
    finally:
        delegate.delete_clicked.disconnect(clicked.append)
    return clicked


def test_the_list_trash_works_but_not_on_a_row_gone_from_the_server(
        tmp_path, monkeypatch, refreshes):
    _answer(monkeypatch, yes=False)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        assert _press_trash(win, 0) == [0]
        win._manifest.get("stitched_2.jpg").server_missing = True
        win._refresh_list_colors()
        assert _press_trash(win, 1) == []
    finally:
        win.close()


def test_the_deleted_photo_on_screen_is_never_saved_back(tmp_path, monkeypatch, refreshes):
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win.file_list.setCurrentRow(1)
        QApplication.processEvents()
        win._edited["stitched_2.jpg"] = True          # unsaved edit on screen
        win._on_delete_clicked(1)
        _finish(win)
        from labeling_tool.session import mask_store
        name = mask_store.mask_name("stitched_2.jpg")
        for folder in (win.output_dir, win.highlight_dir, win.repair15_dir):
            assert not (folder / name).exists()
        assert not (win.output_dir / mask_store.bbox_name("stitched_2.jpg")).exists()
    finally:
        win.close()


def test_a_late_derived_mask_of_a_deleted_photo_leaves_no_file(
        tmp_path, monkeypatch, refreshes):
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        win._on_delete_clicked(1)
        _finish(win)
        from labeling_tool.session import mask_store
        name = mask_store.mask_name("stitched_2.jpg")
        (win.highlight_dir / name).write_bytes(b"late")   # the worker wrote it
        win._on_derived_ready("stitched_2.jpg", None, None)
        assert not (win.highlight_dir / name).exists()
    finally:
        win.close()


def test_rows_changing_during_the_delete_hit_only_the_target(tmp_path, monkeypatch, refreshes):
    import threading
    gate = threading.Event()

    class Slow(_Client):
        def delete_photos(self, **kw):
            gate.wait(5)
            return super().delete_photos(**kw)

    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, Slow(), _user())
    try:
        win._on_delete_clicked(1)
        # meanwhile the first photo goes (e.g. a range change) and the list
        # is rebuilt: the "deleting" mark must stay on stitched_2
        win._manifest.remove("stitched_1.jpg")
        (win._ws.origin_dir / "stitched_1.jpg").unlink()
        win.file_list.blockSignals(True)
        win._reload_data()
        win.file_list.blockSignals(False)
        win._refresh_list_colors()
        row = win.image_files.index("stitched_2.jpg")
        assert win.file_list.item(row).data(ui_builder.DELETE_PENDING_ROLE)
        assert not win.file_list.item(1 - row).data(ui_builder.DELETE_PENDING_ROLE)
        gate.set()
        _finish(win)
        assert win.image_files == ["stitched_3.jpg"]
        assert (win._ws.origin_dir / "stitched_3.jpg").exists()
    finally:
        gate.set()
        win.close()


def test_a_refresh_while_asking_cancels_a_delete_of_a_vanished_photo(
        tmp_path, monkeypatch, refreshes):
    client = _Client()

    def ask(self, label, edits_lost):
        # the question's event loop: a refresh flags the photo gone meanwhile
        self._manifest.get("stitched_2.jpg").server_missing = True
        return True
    monkeypatch.setattr(ViewerMainWindow, "_ask_delete_photo", ask)
    win = _window(tmp_path, monkeypatch, client, _user())
    try:
        win._on_delete_clicked(1)
        assert win._delete_worker is None and client.deletes == []
    finally:
        win.close()


def test_saved_edits_not_uploaded_are_mentioned(tmp_path, monkeypatch, refreshes):
    asked = _answer(monkeypatch, yes=False)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        monkeypatch.setattr(win, "_list_item_mark",
                            lambda fn: "pending" if fn == "stitched_3.jpg" else None)
        win._on_delete_clicked(2)
        assert asked[-1][1] is True
    finally:
        win.close()


def test_an_unclear_result_fetches_the_list_again(tmp_path, monkeypatch, refreshes, warnings):
    import requests
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(requests.Timeout("lost")), _user())
    try:
        before = len(refreshes)
        win._on_delete_clicked(1)
        _finish(win)
        assert len(refreshes) == before + 1
    finally:
        win.close()


def test_a_locked_photo_file_stays_listed_as_gone(tmp_path, monkeypatch, refreshes):
    _answer(monkeypatch)
    win = _window(tmp_path, monkeypatch, _Client(), _user())
    try:
        real = win._ws.remove_photo_files
        monkeypatch.setattr(win._ws, "remove_photo_files",
                            lambda fn, ts: [])           # nothing could be removed
        win._on_delete_clicked(1)
        _finish(win)
        assert "stitched_2.jpg" in win.image_files
        assert win._manifest.get("stitched_2.jpg").server_missing is True
        assert win.file_list.item(1).text() == "45-—"
        del real
    finally:
        win.close()
