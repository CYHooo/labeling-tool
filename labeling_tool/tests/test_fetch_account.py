"""The fetch screen talks to the server as the signed-in account, writes no
key, and sends an expired sign-in back to the sign-in page."""
import pytest
import responses
from PyQt5.QtWidgets import QApplication

from labeling_tool import auth
from labeling_tool.api.errors import ViewerApiError
from labeling_tool.core import i18n
from labeling_tool.ui import fetch_dialog as fd
from labeling_tool.ui import icons

_app = QApplication.instance() or QApplication([])
BASE = "https://defect.milespace.co.kr"
SESSIONS = f"{BASE}/api/viewer/sessions/"


@pytest.fixture
def boxes(monkeypatch):
    shown = []
    for kind in ("warning", "critical", "information"):
        monkeypatch.setattr(fd.QMessageBox, kind, staticmethod(
            lambda parent, title, text, *a, **k: shown.append(text)))
    return shown


def _dialog(user=None, key=""):
    return fd.FetchDialog(base=BASE, key=key, user=user)


@responses.activate
def test_the_job_list_is_asked_for_with_the_account_token_and_no_key():
    responses.add(responses.GET, SESSIONS, json={"sessions": [{"sessionId": 7}]})
    dlg = _dialog(auth.User("kim", token="t0k", server=BASE))
    try:
        dlg._load_sessions()
        headers = responses.calls[0].request.headers
        assert headers["Authorization"] == "Bearer t0k"
        assert "X-Viewer-Api-Key" not in headers
        assert dlg.cb_session.count() == 1
    finally:
        dlg.close()


@responses.activate
def test_an_account_of_another_server_sends_no_token_here():
    responses.add(responses.GET, SESSIONS, json={"sessions": []})
    dlg = _dialog(auth.User("kim", token="t0k", server="https://other.example.com"),
                  key="saved-for-this-server")
    try:
        dlg._load_sessions()
        headers = responses.calls[0].request.headers
        assert "Authorization" not in headers
        assert headers["X-Viewer-Api-Key"] == "saved-for-this-server"
    finally:
        dlg.close()


def test_an_expired_sign_in_says_so_and_goes_back(boxes):
    dlg = _dialog(auth.User("kim", token="old", server=BASE))
    try:
        def expired():
            dlg.client.auth_expired = True               # what the client records
            raise ViewerApiError("UNAUTHORIZED", "unauthorized", 401)
        dlg.client.list_sessions = expired
        dlg._load_sessions()
        assert boxes == [i18n.tr("signin_expired")]
        assert not dlg.cb_session.isEditable()           # no "type the job ID instead"
        QApplication.processEvents()                     # the deferred way back
        assert dlg.go_back and dlg.result() == dlg.Rejected
    finally:
        dlg.close()


def test_another_failure_still_offers_typing_the_job_id(boxes):
    dlg = _dialog(auth.User("kim", token="t", server=BASE))
    try:
        def down():
            raise ViewerApiError("X", "boom", 500)
        dlg.client.list_sessions = down
        dlg._load_sessions()
        assert len(boxes) == 1 and dlg.cb_session.isEditable()
        QApplication.processEvents()
        assert not dlg.go_back
    finally:
        dlg.close()


def test_the_fetch_screen_cannot_save_a_key():
    assert not hasattr(fd, "save_config")
    dlg = _dialog()
    try:
        assert not hasattr(dlg, "key")
    finally:
        dlg.close()


def test_the_buttons_keep_their_icons_a_space_from_the_text():
    dlg = _dialog()
    try:
        for btn in (dlg.btn_back, dlg.btn_fetch):
            assert not btn.icon().isNull() and btn.iconSize() == icons.TEXT_ICON_SIZE
    finally:
        dlg.close()


def test_the_fetch_screen_has_no_how_to_text():
    """Field names, the two choices and the status line only."""
    from PyQt5.QtWidgets import QLabel
    dlg = _dialog()
    try:
        for label in dlg.findChildren(QLabel):
            assert len(label.text()) <= 12, label.text()
    finally:
        dlg.close()
