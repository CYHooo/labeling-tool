"""The login dialog's first page: ID / PW plus the server (BASE URL / Key);
only a signed-in user reaches the jobs page, and the sign-in lasts until
log-out even when app.py reopens the dialog."""
import pytest
from PyQt5.QtWidgets import QApplication

from labeling_tool import auth
from labeling_tool.ui import login_dialog as ld

_app = QApplication.instance() or QApplication([])

SAVED_IDS = []


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    SAVED_IDS.clear()
    monkeypatch.setattr(ld, "load_config", lambda: {"userId": "admin", "base": "https://a", "apiKey": "k"})
    monkeypatch.setattr(ld, "save_config", lambda base, key: None)
    monkeypatch.setattr(ld, "save_user_id", SAVED_IDS.append)
    monkeypatch.setattr(ld, "DEFAULT_DATA_ROOT", tmp_path)
    created = []
    orig = ld.LoginDialog.__init__

    def _track(self, *a, **k):
        orig(self, *a, **k)
        created.append(self)

    monkeypatch.setattr(ld.LoginDialog, "__init__", _track)
    yield
    for d in created:
        d.close()


def test_starts_on_sign_in_with_the_remembered_id_and_no_password():
    dlg = ld.LoginDialog()
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.ed_user.text() == "admin" and dlg.ed_password.text() == ""
    page = dlg.pages.widget(ld.PAGE_SIGN_IN)
    for w in (dlg.ed_user, dlg.ed_password, dlg.ed_base, dlg.ed_key, dlg.btn_sign_in):
        assert page.isAncestorOf(w)
    assert dlg.user is None


def test_the_dev_account_reaches_the_jobs_page_and_is_remembered():
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    assert dlg.user == auth.User("admin")
    assert dlg.pages.currentIndex() == ld.PAGE_WORK
    assert SAVED_IDS == ["admin"]
    assert "admin" in dlg.lbl_user.text()


def test_a_wrong_password_stays_on_sign_in_with_an_inline_error():
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("nope")
    dlg.btn_sign_in.click()
    assert dlg.user is None
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.lbl_sign_in_error.text()
    assert SAVED_IDS == []


def test_enter_in_the_password_field_signs_in():
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("admin")
    dlg.ed_password.returnPressed.emit()
    assert dlg.pages.currentIndex() == ld.PAGE_WORK


def test_an_empty_server_does_not_block_sign_in():
    """Local jobs open offline; the server is only needed to fetch or upload."""
    dlg = ld.LoginDialog()
    dlg.ed_base.setText("")
    dlg.ed_key.setText("")
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    assert dlg.pages.currentIndex() == ld.PAGE_WORK


def test_a_signed_in_user_reopens_on_the_jobs_page():
    """app.py reopens the dialog after a cancelled fetch or a failed few-shot
    load; that must not ask for the password again."""
    dlg = ld.LoginDialog(user=auth.User("admin"))
    assert dlg.pages.currentIndex() == ld.PAGE_WORK
    assert dlg.user == auth.User("admin")


def test_log_out_returns_to_sign_in_and_forgets_the_password():
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    dlg.btn_log_out.click()
    assert dlg.user is None
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.ed_password.text() == ""


def test_the_authenticator_is_replaceable():
    class Server:
        def login(self, uid, pw, **_server):
            if (uid, pw) == ("kim", "pw1"):
                return auth.User("kim")
            raise auth.AuthError("no")

    dlg = ld.LoginDialog(authenticator=Server())
    dlg.ed_user.setText("kim")
    dlg.ed_password.setText("pw1")
    dlg.btn_sign_in.click()
    assert dlg.user == auth.User("kim")


def test_the_sign_in_page_follows_the_language(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    dlg = ld.LoginDialog()
    i18n.set_language("en")
    en = dlg.btn_sign_in.text()
    i18n.set_language("ko")
    assert dlg.btn_sign_in.text() != en
    assert dlg.btn_sign_in.text() == i18n.tr("signin_button")


def test_the_password_has_focus_when_the_id_is_remembered():
    dlg = ld.LoginDialog()
    dlg.show()
    QApplication.processEvents()
    assert dlg.focusWidget() is dlg.ed_password


def test_a_failed_id_save_never_blocks_sign_in(monkeypatch):
    """The remembered ID is a convenience: a read-only or full disk must not
    turn the first screen into a crash (an uncaught slot error aborts PyQt5)."""
    def boom(_uid):
        raise OSError("read-only")
    monkeypatch.setattr(ld, "save_user_id", boom)
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    assert dlg.pages.currentIndex() == ld.PAGE_WORK


def test_signing_in_saves_a_complete_server(monkeypatch):
    saved = []
    monkeypatch.setattr(ld, "save_config", lambda b, k: saved.append((b, k)))
    dlg = ld.LoginDialog()
    dlg.ed_base.setText("https://new")
    dlg.ed_key.setText("k2")
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    assert saved == [("https://new", "k2")]


def test_a_new_job_without_a_server_goes_back_to_sign_in_keeping_the_password():
    dlg = ld.LoginDialog()
    dlg.ed_base.setText("")
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    dlg.btn_new_job.click()
    assert dlg.mode is None
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.ed_password.text() == "admin"
    assert dlg.lbl_sign_in_error.text()
    assert dlg.ed_base.hasFocus() or dlg.focusWidget() in (dlg.ed_base, None)


def test_enter_in_the_id_with_no_password_moves_to_the_password():
    dlg = ld.LoginDialog()
    dlg.show()
    dlg.ed_user.returnPressed.emit()
    QApplication.processEvents()
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.lbl_sign_in_error.text() == ""
    assert dlg.focusWidget() is dlg.ed_password


def test_typing_clears_the_error():
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("nope")
    dlg.btn_sign_in.click()
    assert dlg.lbl_sign_in_error.text()
    dlg.ed_password.setText("admi")
    assert dlg.lbl_sign_in_error.text() == ""


def test_a_refused_id_is_not_logged(monkeypatch):
    lines = []
    import logging
    monkeypatch.setattr(ld, "vlog", lambda: type("L", (), {"info": lambda s, *a: lines.append(a),
                                                          "warning": lambda s, *a: lines.append(a)})())
    dlg = ld.LoginDialog()
    dlg.ed_user.setText("secret-typed-here")
    dlg.ed_password.setText("x")
    dlg.btn_sign_in.click()
    assert lines and not any("secret-typed-here" in str(a) for a in lines)


def test_a_language_switch_keeps_which_message_is_shown(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    i18n.set_language("ko")
    dlg = ld.LoginDialog()
    dlg.ed_base.setText("")
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    dlg.btn_new_job.click()
    i18n.set_language("en")
    assert dlg.lbl_sign_in_error.text() == i18n.tr("signin_server_required")
    i18n.set_language("ko")


def test_a_failed_server_save_never_blocks_opening_or_fetching(monkeypatch, tmp_path):
    def boom(*_a):
        raise OSError("disk full")
    monkeypatch.setattr(ld, "save_config", boom)
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    assert dlg.pages.currentIndex() == ld.PAGE_WORK
    dlg.btn_new_job.click()
    assert dlg.mode == ld.MODE_ONLINE


def test_the_version_has_no_variant_suffix(monkeypatch):
    """There is only one package now; '(full)' told the user nothing."""
    from labeling_tool.update.version import BuildInfo
    monkeypatch.setattr(ld, "read_build_info", lambda: BuildInfo(version="0.2.4", variant="full", commit="abc1234", runtime="r1"))
    dlg = ld.LoginDialog()
    assert "0.2.4" in dlg.lbl_version.text() and "full" not in dlg.lbl_version.text()


def _signed_in(qtbot_show=True):
    dlg = ld.LoginDialog(user=auth.User("admin"))
    dlg.resize(760, 480)
    dlg.show()
    QApplication.processEvents()
    return dlg


def test_new_job_is_the_primary_button_at_the_top_right_of_the_jobs_list():
    dlg = _signed_in()
    btn, table = dlg.btn_new_job, dlg.tbl_jobs
    assert btn.objectName() == "primaryAction"
    top_right = btn.mapTo(dlg, btn.rect().topRight())
    table_top = table.mapTo(dlg, table.rect().topLeft())
    assert top_right.y() < table_top.y()                       # above the list
    assert top_right.x() > table.mapTo(dlg, table.rect().topRight()).x() - 20   # flush right


def test_the_user_and_log_out_sit_in_the_bottom_row_only_when_signed_in():
    dlg = _signed_in()
    assert dlg.lbl_user.isVisible() and dlg.btn_log_out.isVisible()
    row_y = lambda w: w.mapTo(dlg, w.rect().center()).y()
    assert abs(row_y(dlg.btn_log_out) - row_y(dlg.btn_check_update)) <= 4   # the bottom row
    dlg.btn_log_out.click()
    QApplication.processEvents()
    assert not dlg.lbl_user.isVisible() and not dlg.btn_log_out.isVisible()


def test_the_dialog_buttons_carry_icons():
    dlg = _signed_in()
    for btn in (dlg.btn_new_job, dlg.btn_open_job, dlg.btn_log_out, dlg.btn_check_update,
                dlg.btn_sign_in, dlg.btn_fewshot):
        assert not btn.icon().isNull(), btn.text()


@pytest.mark.parametrize("error,key", [
    (auth.ServerSignInRefused("x"), "signin_error_server"),
    (auth.NoToolPermission("x"), "err_no_tool_permission"),
    (auth.ServerUnreachable("x"), "err_network"),
])
def test_a_server_refusal_shows_plain_text(error, key):
    from labeling_tool.core import i18n

    class Server:
        def login(self, uid, pw, **server):
            self.server = server
            raise error

    srv = Server()
    dlg = ld.LoginDialog(authenticator=srv)
    dlg.ed_password.setText("pw")
    dlg.btn_sign_in.click()
    assert dlg.user is None
    assert dlg.lbl_sign_in_error.text() == i18n.tr(key)
    assert srv.server == {"base": "https://a", "key": "k"}


def test_logging_out_drops_the_server_token(monkeypatch):
    dropped = []
    monkeypatch.setattr(auth, "logout", lambda user, key: dropped.append((user, key)))

    class Server:
        def login(self, uid, pw, **server):
            return auth.User("kim", token="t", server="https://a")

    dlg = ld.LoginDialog(authenticator=Server())
    dlg.ed_password.setText("pw")
    dlg.btn_sign_in.click()
    dlg.btn_log_out.click()
    assert [(u.token, k) for u, k in dropped] == [("t", "k")]


@pytest.mark.parametrize("error", [auth.ServerSignInRefused("x"), RuntimeError("boom")])
def test_the_wait_cursor_is_always_restored(error):
    from labeling_tool.core import i18n

    class Server:
        def login(self, uid, pw, **server):
            raise error

    dlg = ld.LoginDialog(authenticator=Server())
    dlg.ed_password.setText("pw")
    dlg.btn_sign_in.click()
    assert QApplication.overrideCursor() is None
    if isinstance(error, RuntimeError):
        assert dlg.lbl_sign_in_error.text() == i18n.tr("err_unknown")


def test_a_shown_server_message_follows_the_language(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)

    class Server:
        def login(self, uid, pw, **server):
            raise auth.NoToolPermission("x")

    dlg = ld.LoginDialog(authenticator=Server())
    dlg.ed_password.setText("pw")
    dlg.btn_sign_in.click()
    i18n.set_language("en")
    assert dlg.lbl_sign_in_error.text() == i18n.tr("err_no_tool_permission")
