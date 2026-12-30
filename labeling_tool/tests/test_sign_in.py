"""The login dialog's first page: ID and password, nothing else to type. The
server is built in. Only a signed-in user on the newest version reaches the
jobs page, and the sign-in lasts until log-out even when app.py reopens the
dialog."""
import re

import pytest
from PyQt5.QtWidgets import QApplication

from labeling_tool import auth
from labeling_tool.api import server
from labeling_tool.ui import icons
from labeling_tool.ui import login_dialog as ld
from labeling_tool.update import ui as update_ui

_app = QApplication.instance() or QApplication([])

SAVED_IDS = []
CONFIG = {}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    SAVED_IDS.clear()
    CONFIG.clear()
    CONFIG.update({"userId": "admin"})           # a PC that never saved a key
    monkeypatch.setattr(ld, "load_config", lambda: dict(CONFIG))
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


class _Server:
    """An authenticator standing in for the server: every sign-in succeeds
    with a token of the built-in server."""

    def __init__(self):
        self.asked = []

    def login(self, uid, pw, **where):
        self.asked.append(where)
        return auth.User(uid.strip(), token="t0k", server=server.SERVER_BASE)


@pytest.fixture
def gate(monkeypatch):
    """The update check at sign-in, held: the test answers it with
    gate.answer(update_ui.PROCEED / STAY / QUIT)."""
    class Gate:
        callbacks, abandoned = [], []

        def abandon(self):
            self.abandoned.append(True)

        def answer(self, result):
            self.callbacks.pop()(result)

    held = Gate()
    Gate.callbacks, Gate.abandoned = [], []

    def require(parent, on_done, **kw):
        held.callbacks.append(on_done)
        return held

    monkeypatch.setattr(update_ui, "require_update_at_sign_in", require)
    return held


@pytest.fixture
def logouts(monkeypatch):
    dropped = []
    monkeypatch.setattr(auth, "logout", lambda user, *a, **k: dropped.append(user))
    return dropped


def _sign_in(dlg, password="pw"):
    dlg.ed_password.setText(password)
    dlg.btn_sign_in.click()


def test_starts_on_sign_in_with_the_remembered_id_and_no_password():
    dlg = ld.LoginDialog()
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.ed_user.text() == "admin" and dlg.ed_password.text() == ""
    page = dlg.pages.widget(ld.PAGE_SIGN_IN)
    for w in (dlg.ed_user, dlg.ed_password, dlg.btn_sign_in):
        assert page.isAncestorOf(w)
    assert dlg.user is None


def test_the_sign_in_page_asks_for_the_id_and_the_password_only():
    """No server address, no key: nothing else can be typed anywhere."""
    from PyQt5.QtWidgets import QLineEdit
    dlg = ld.LoginDialog()
    assert set(dlg.findChildren(QLineEdit)) == {dlg.ed_user, dlg.ed_password}
    for gone in ("ed_base", "ed_key", "lbl_server", "btn_check_update", "lbl_upload",
                 "lbl_user"):
        assert not hasattr(dlg, gone), gone


def test_language_and_version_are_on_the_sign_in_page_only():
    dlg = ld.LoginDialog()
    sign_in, jobs = (dlg.pages.widget(i) for i in (ld.PAGE_SIGN_IN, ld.PAGE_WORK))
    for w in (dlg.cmb_language, dlg.lbl_language, dlg.lbl_version):
        assert sign_in.isAncestorOf(w) and not jobs.isAncestorOf(w)
    dlg.resize(680, 460)
    dlg.show()
    QApplication.processEvents()
    bottom = dlg.cmb_language.mapTo(dlg, dlg.cmb_language.rect().center()).y()
    assert bottom > dlg.btn_sign_in.mapTo(dlg, dlg.btn_sign_in.rect().bottomLeft()).y()


def test_the_dev_account_reaches_the_jobs_page_and_is_remembered():
    """The server cannot be reached (conftest): the local account still
    opens the jobs on this PC."""
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    assert dlg.user == auth.User("admin") and dlg.user.token is None
    assert dlg.pages.currentIndex() == ld.PAGE_WORK
    assert SAVED_IDS == ["admin"]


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


def test_a_signed_in_user_reopens_on_the_jobs_page():
    """app.py reopens the dialog after a cancelled fetch;
    that must not ask for the password again."""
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


def test_signing_in_asks_the_built_in_server_without_a_key():
    srv = _Server()
    dlg = ld.LoginDialog(authenticator=srv)
    _sign_in(dlg)
    assert srv.asked == [{"base": "https://defect.milespace.co.kr", "key": ""}]
    assert dlg.user.token == "t0k"


def test_a_key_an_older_version_saved_for_this_server_still_goes_along():
    CONFIG.update({"base": server.SERVER_BASE + "/", "apiKey": "old-key"})
    srv = _Server()
    _sign_in(ld.LoginDialog(authenticator=srv))
    assert srv.asked == [{"base": server.SERVER_BASE, "key": "old-key"}]


def test_a_key_saved_for_another_server_is_not_sent_to_this_one():
    CONFIG.update({"base": "https://old.example.com", "apiKey": "other-key"})
    srv = _Server()
    _sign_in(ld.LoginDialog(authenticator=srv))
    assert srv.asked == [{"base": server.SERVER_BASE, "key": ""}]


def test_signing_in_writes_the_id_and_never_a_server_or_key():
    assert not hasattr(ld, "save_config")
    _sign_in(ld.LoginDialog(authenticator=_Server()))
    assert SAVED_IDS == ["admin"]


def test_a_new_job_without_a_server_sign_in_goes_back_keeping_the_password():
    """Signed in with the local account while the server was unreachable:
    there is nothing to fetch with."""
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    dlg.btn_new_job.click()
    assert dlg.mode is None and dlg.user is None
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.ed_password.text() == "admin"
    assert dlg.lbl_sign_in_error.text() == ld.i18n.tr("signin_offline_no_fetch")


def test_a_new_job_goes_to_the_built_in_server_with_the_account():
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    dlg.btn_new_job.click()
    assert dlg.mode == ld.MODE_ONLINE and dlg.result() == dlg.Accepted
    assert (dlg.base, dlg.key) == (server.SERVER_BASE, "")
    assert server.token_for(dlg.user, dlg.base) == "t0k"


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
    dlg.ed_password.setText("admin")
    dlg.btn_sign_in.click()
    dlg.btn_new_job.click()
    i18n.set_language("en")
    assert dlg.lbl_sign_in_error.text() == i18n.tr("signin_offline_no_fetch")
    i18n.set_language("ko")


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


def test_log_out_is_at_the_top_right_with_new_job_beside_it():
    dlg = _signed_in()
    new, out, table = dlg.btn_new_job, dlg.btn_log_out, dlg.tbl_jobs
    assert new.objectName() == "primaryAction"
    table_top = table.mapTo(dlg, table.rect().topLeft()).y()
    table_right = table.mapTo(dlg, table.rect().topRight()).x()
    out_corner = out.mapTo(dlg, out.rect().topRight())
    assert out_corner.y() < table_top                       # above the list
    assert out_corner.x() > table_right - 20                # flush right
    new_right = new.mapTo(dlg, new.rect().topRight())
    assert new_right.y() < table_top and new_right.x() < out_corner.x()


def test_the_jobs_page_shows_only_the_list_and_its_three_buttons():
    """No signed-in line, no language, no version, no update button, no
    "upload: possible" line."""
    from PyQt5.QtWidgets import QComboBox, QLabel, QPushButton
    dlg = _signed_in()
    page = dlg.pages.widget(ld.PAGE_WORK)
    assert set(page.findChildren(QPushButton)) == {
        dlg.btn_new_job, dlg.btn_open_job, dlg.btn_log_out}
    assert page.findChildren(QComboBox) == []
    texts = [w.text() for w in page.findChildren(QLabel) if w.isVisible() and w.text()]
    assert texts == [dlg.lbl_jobs_title.text(), dlg.lbl_jobs_empty.text()]
    assert not dlg.cmb_language.isVisible() and not dlg.lbl_version.isVisible()


def test_the_dialog_buttons_carry_icons_a_space_away_from_their_text():
    dlg = _signed_in()
    for btn in (dlg.btn_new_job, dlg.btn_open_job, dlg.btn_log_out, dlg.btn_sign_in):
        assert not btn.icon().isNull(), btn.text()
        assert btn.iconSize() == icons.TEXT_ICON_SIZE, btn.text()
        assert not btn.text().startswith(" ")


def test_new_job_is_a_plus_and_open_is_the_open_in_new_arrow():
    dlg = _signed_in()

    def shows(btn, name, primary=False):
        want = icons.text_icon(name, primary).pixmap(icons.TEXT_ICON_SIZE).toImage()
        return btn.icon().pixmap(icons.TEXT_ICON_SIZE).toImage() == want
    assert shows(dlg.btn_new_job, "plus", primary=True)
    assert shows(dlg.btn_open_job, "external-link")


@pytest.mark.parametrize("error,key", [
    (auth.ServerSignInRefused("x"), "signin_error_server"),
    (auth.NoToolPermission("x"), "err_no_tool_permission"),
    (auth.ServerUnreachable("x"), "err_network"),
])
def test_a_server_refusal_shows_plain_text(error, key):
    from labeling_tool.core import i18n

    class Server:
        def login(self, uid, pw, **server):
            raise error

    dlg = ld.LoginDialog(authenticator=Server())
    dlg.ed_password.setText("pw")
    dlg.btn_sign_in.click()
    assert dlg.user is None
    assert dlg.lbl_sign_in_error.text() == i18n.tr(key)


def test_logging_out_drops_the_server_token(logouts):
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    dlg.btn_log_out.click()
    assert [u.token for u in logouts] == ["t0k"]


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


# --- the update check between the sign-in and the jobs page ---------------------

def test_a_dev_build_goes_straight_to_the_jobs_page():
    """No release build, no check (update/ui.py): nothing is held."""
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    assert dlg.pages.currentIndex() == ld.PAGE_WORK and dlg.user.token == "t0k"


def test_while_checking_the_page_says_so_and_nobody_is_signed_in_yet(gate):
    from labeling_tool.core import i18n
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.user is None
    assert dlg.lbl_sign_in_error.text() == i18n.tr("signin_checking_update")
    assert "e06c6c" not in dlg.lbl_sign_in_error.styleSheet()      # not an error
    for w in (dlg.ed_user, dlg.ed_password, dlg.btn_sign_in):
        assert not w.isEnabled()


def test_enter_again_while_checking_does_not_sign_in_twice(gate):
    srv = _Server()
    dlg = ld.LoginDialog(authenticator=srv)
    _sign_in(dlg)
    dlg._on_sign_in()
    dlg.ed_password.returnPressed.emit()
    assert len(srv.asked) == 1 and len(gate.callbacks) == 1


def test_up_to_date_opens_the_jobs_page(gate, logouts):
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    gate.answer(update_ui.PROCEED)
    assert dlg.pages.currentIndex() == ld.PAGE_WORK and dlg.user.token == "t0k"
    assert dlg.lbl_sign_in_error.text() == "" and dlg.btn_sign_in.isEnabled()
    assert logouts == [] and SAVED_IDS == ["admin"]


def test_cancelling_the_update_stays_on_the_sign_in_page_signed_out(gate, logouts):
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    gate.answer(update_ui.STAY)
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN and dlg.user is None
    assert [u.token for u in logouts] == ["t0k"]          # the server forgets it too
    assert dlg.btn_sign_in.isEnabled() and dlg.ed_password.isEnabled()
    assert dlg.lbl_sign_in_error.text() == ""
    assert dlg.result() != dlg.Accepted and not dlg.quit_for_update
    _sign_in(dlg)                                         # and can try again
    assert len(gate.callbacks) == 1


def test_an_update_being_installed_closes_the_dialog_for_the_app_to_quit(gate, logouts):
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    gate.answer(update_ui.QUIT)
    assert dlg.quit_for_update and dlg.result() == dlg.Rejected
    assert dlg.user is None and [u.token for u in logouts] == ["t0k"]


def test_closing_the_dialog_while_checking_leaves_nobody_signed_in(gate, logouts):
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    dlg.reject()
    assert dlg.user is None and [u.token for u in logouts] == ["t0k"]
    assert gate.abandoned == [True]
    gate.answer(update_ui.PROCEED)                        # a late answer changes nothing
    assert dlg.user is None and dlg.pages.currentIndex() == ld.PAGE_SIGN_IN


def test_a_check_that_blows_up_lets_the_user_in(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no thread for you")
    monkeypatch.setattr(update_ui, "require_update_at_sign_in", boom)
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    assert dlg.pages.currentIndex() == ld.PAGE_WORK and dlg.user is not None


def test_a_wrong_password_never_starts_the_update_check(gate):
    dlg = ld.LoginDialog()
    dlg.ed_password.setText("nope")
    dlg.btn_sign_in.click()
    assert gate.callbacks == []


def test_the_real_check_is_asked_with_the_dialog_as_parent(monkeypatch):
    seen = []
    monkeypatch.setattr(update_ui, "require_update_at_sign_in",
                        lambda parent, on_done, **kw: seen.append(parent) or on_done(update_ui.PROCEED))
    dlg = ld.LoginDialog(authenticator=_Server())
    _sign_in(dlg)
    assert seen == [dlg] and dlg.pages.currentIndex() == ld.PAGE_WORK


# --- an expired sign-in ---------------------------------------------------------

def test_the_sign_in_page_can_open_with_a_notice(monkeypatch, tmp_path):
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    dlg = ld.LoginDialog(notice="signin_expired")
    assert dlg.pages.currentIndex() == ld.PAGE_SIGN_IN
    assert dlg.lbl_sign_in_error.text() == i18n.tr("signin_expired")
    i18n.set_language("en")
    assert dlg.lbl_sign_in_error.text() == i18n.tr("signin_expired")
    dlg.ed_password.setText("a")
    assert dlg.lbl_sign_in_error.text() == ""


def test_no_text_on_either_page_explains_how_to_use_it():
    """Only field names, buttons, the list and the version: no how-to lines."""
    from PyQt5.QtWidgets import QLabel
    dlg = _signed_in()
    for page in (ld.PAGE_SIGN_IN, ld.PAGE_WORK):
        for label in dlg.pages.widget(page).findChildren(QLabel):
            assert len(label.text()) <= 30, label.text()


# every message the sign-in page can show under its button
SIGN_IN_MESSAGES = (
    "signin_error", "signin_error_server", "signin_first_login", "signin_locked",
    "signin_expired", "signin_offline_no_fetch", "signin_checking_update",
    "err_no_tool_permission", "err_forbidden", "err_network", "err_server",
    "err_request", "err_unknown",
)


def test_every_sign_in_failure_has_one_of_the_listed_messages():
    import inspect
    keys = {cls.message_key for _, cls in inspect.getmembers(auth, inspect.isclass)
            if issubclass(cls, auth.AuthError)}
    assert keys <= set(SIGN_IN_MESSAGES)


@pytest.mark.parametrize("lang", ["ko", "zh", "en"])
def test_no_sign_in_message_is_cut_off(monkeypatch, tmp_path, lang):
    """The room under the button is fixed, so it has to hold the longest
    message of every language."""
    from PyQt5.QtCore import Qt
    from labeling_tool.core import i18n
    monkeypatch.setattr(i18n, "_settings_home", lambda: tmp_path)
    i18n.set_language(lang)
    dlg = ld.LoginDialog()
    dlg.show()
    QApplication.processEvents()
    label = dlg.lbl_sign_in_error
    assert label.width() == ld.SIGN_IN_WIDTH
    for key in SIGN_IN_MESSAGES:
        needed = label.fontMetrics().boundingRect(
            0, 0, label.width(), 1000, Qt.TextWordWrap | Qt.AlignHCenter,
            re.sub("<[^>]+>", "", dlg._sign_in_text(key).replace("<br>", "\n")))
        assert needed.height() <= label.height(), (lang, key, i18n.tr(key))


def test_the_first_sign_in_message_links_to_the_web_site():
    dlg = ld.LoginDialog()
    dlg._show_sign_in_message("signin_first_login")
    label = dlg.lbl_sign_in_error
    assert 'href="https://defect.milespace.co.kr/accounts/login/"' in label.text()
    assert label.openExternalLinks()
    dlg._show_sign_in_message("signin_error")
    assert "<" not in label.text()


def test_a_message_does_not_move_the_log_in_button():
    dlg = ld.LoginDialog()
    dlg.show()
    QApplication.processEvents()
    before = dlg.btn_sign_in.mapTo(dlg, dlg.btn_sign_in.rect().topLeft())
    dlg._show_sign_in_message("signin_offline_no_fetch")
    QApplication.processEvents()
    assert dlg.btn_sign_in.mapTo(dlg, dlg.btn_sign_in.rect().topLeft()) == before


def test_open_keeps_its_own_size_at_the_bottom_right(tmp_path):
    import json
    job = tmp_path / "session_3"
    job.mkdir()
    (job / "manifest.json").write_text(json.dumps({"sessionId": 3, "base": "", "photos": {}}))
    dlg = _signed_in()
    btn, table = dlg.btn_open_job, dlg.tbl_jobs
    assert btn.width() < table.width() // 2
    right = btn.mapTo(dlg, btn.rect().topRight()).x()
    assert abs(right - table.mapTo(dlg, table.rect().topRight()).x()) <= 2
