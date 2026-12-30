"""labeling_tool.app.main(): argv handling (--selftest short-circuit,
QApplication built from the passed-in argv, not the process's sys.argv)."""

import sys

import pytest

from labeling_tool import app as app_module
from labeling_tool.update import ui as update_ui

# main() builds a QIcon before any dialog; QIcon needs a real QApplication
# even though main()'s own QApplication is faked below. Without this the file
# only passed when an earlier test file had created one.
from PyQt5.QtWidgets import QApplication  # noqa: E402
_real_app = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_periodic_timer(monkeypatch):
    """main() starts a 4-hour QTimer; a test has no use for a real one."""
    monkeypatch.setattr(update_ui, "start_periodic_checks", lambda *a, **k: None)


class _FakeApp:
    """Stands in for QApplication: records the argv it was built with and
    returns immediately from exec_() (never actually shows a window)."""
    captured_argv = None

    def __init__(self, argv):
        _FakeApp.captured_argv = argv

    def setApplicationName(self, *_a):
        pass

    def setDesktopFileName(self, *_a):
        pass

    def setStyle(self, *_a):           # macOS only
        pass

    def setStyleSheet(self, *_a, **_k):
        pass

    def setWindowIcon(self, *_a, **_k):
        pass


class _RejectingLoginDialog:
    """A login dialog whose exec_() reports "cancelled" so main() returns
    right after building QApplication, without opening any real window."""
    def __init__(self, *a, **k):
        self.user = None

    def exec_(self):
        return 0


def test_main_builds_qapplication_from_passed_argv(monkeypatch):
    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _RejectingLoginDialog)
    monkeypatch.setattr(sys, "argv", ["LabelingTool.exe", "--ignored-process-arg"])

    rc = app_module.main(["--some-flag"])

    assert rc == 0
    assert _FakeApp.captured_argv == ["LabelingTool.exe", "--some-flag"]


# ------------------------------------------- app-layer update: apply + recover

def test_main_applies_an_update_and_reports_failure(monkeypatch, tmp_path, capsys):
    from labeling_tool.update import patch
    seen = {}
    monkeypatch.setattr(patch, "apply_patch",
                        lambda z, root, sha: seen.update(z=z, sha=sha))
    assert app_module.main(["--apply-update", str(tmp_path / "u.zip"), "--sha256", "a" * 64]) == 0
    assert seen["sha"] == "a" * 64
    assert str(seen["z"]) == str(tmp_path / "u.zip")

    def boom(*a, **k):
        raise patch.PatchError("runtime mismatch")
    monkeypatch.setattr(patch, "apply_patch", boom)
    assert app_module.main(["--apply-update", str(tmp_path / "u.zip"), "--sha256", "a" * 64]) == 1
    assert "runtime mismatch" in capsys.readouterr().err


def test_main_recovers_an_interrupted_update_before_anything_else(monkeypatch):
    from labeling_tool import selftest
    from labeling_tool.update import checker, patch
    order = []
    # a Mac replaces the whole bundle instead: test_update_mac_ui.py
    monkeypatch.setattr(checker, "current_platform", lambda: checker.WINDOWS)
    monkeypatch.setattr("labeling_tool.core.app_paths.is_frozen", lambda: True)
    monkeypatch.setattr(patch, "recover", lambda root: order.append("recover") or False)
    monkeypatch.setattr(patch, "cleanup", lambda root: order.append("cleanup"))
    monkeypatch.setattr(selftest, "run_selftest", lambda v: order.append("selftest") or 0)
    app_module.main(["--selftest=full"])
    assert order == ["recover", "cleanup", "selftest"]


def test_a_recovery_without_write_access_does_not_stop_startup(monkeypatch):
    # Linux: the app runs unprivileged and /opt is root-owned, so touching
    # the install dir can fail. Starting the app matters more.
    from labeling_tool import selftest
    from labeling_tool.update import patch

    def denied(root):
        raise PermissionError(13, "Permission denied", str(root))

    monkeypatch.setattr("labeling_tool.core.app_paths.is_frozen", lambda: True)
    monkeypatch.setattr(patch, "recover", denied)
    monkeypatch.setattr(patch, "cleanup", denied)
    monkeypatch.setattr(selftest, "run_selftest", lambda v: 7)
    assert app_module.main(["--selftest=full"]) == 7


def test_main_starts_the_periodic_check(monkeypatch):
    started = []
    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _RejectingLoginDialog)
    monkeypatch.setattr(update_ui, "start_periodic_checks", lambda *a, **k: started.append(a))
    app_module.main([])
    assert started == [()]


def test_a_reopened_login_keeps_the_signed_in_user(monkeypatch):
    """Back from the fetch screen, app.py builds a new login dialog; it must
    get the user in, or the user would type the password again."""
    from labeling_tool import auth
    from labeling_tool.ui import login_dialog as ld
    seen = []

    class _Login:
        def __init__(self, *a, user=None, **k):
            seen.append(user)
            self.user = user or auth.User("admin")
            self.mode, self.base, self.key = ld.MODE_ONLINE, "https://a", "k"
            self.workspace = self.manifest = None

        def exec_(self):
            return 1 if len(seen) == 1 else 0     # second time: cancel

    class _Fetch:
        def __init__(self, **k):
            self.go_back = True

        def exec_(self):
            return 0

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _Login)
    monkeypatch.setattr(app_module, "FetchDialog", _Fetch)
    assert app_module.main([]) == 0
    assert seen == [None, auth.User("admin")]



def test_a_range_fetch_opens_the_window_on_those_photos(monkeypatch):
    from labeling_tool import auth
    from labeling_tool.session.focus import PhotoFocus
    from labeling_tool.ui import login_dialog as ld
    focus = PhotoFocus(5, 10, ("a.jpg",))
    made = []

    class _Login:
        def __init__(self, *a, user=None, **k):
            self.user = auth.User("admin")
            self.mode, self.base, self.key = ld.MODE_ONLINE, "https://a", "k"
            self.workspace = self.manifest = None

        def exec_(self):
            return 1

    class _Fetch:
        def __init__(self, **k):
            self.go_back = False
            self.workspace = type("W", (), {"session_id": 1})()
            self.manifest, self.focus = type("M", (), {"photos": {}})(), focus

        def exec_(self):
            return 1

    class _Window:
        def __init__(self, workspace, manifest, client, focus=None, user=None):
            made.append(focus)

        def show(self):
            pass

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _Login)
    monkeypatch.setattr(app_module, "FetchDialog", _Fetch)
    monkeypatch.setattr(app_module, "ViewerMainWindow", _Window)
    monkeypatch.setattr(app_module, "ViewerApiClient", lambda **k: None)
    monkeypatch.setattr(_FakeApp, "exec_", lambda self: 0, raising=False)
    monkeypatch.setattr(update_ui, "prompt_pending_update", lambda: None)
    app_module.main([])
    assert made == [focus]


@pytest.mark.parametrize("updating", [False, True])
def test_going_back_reopens_the_job_list_for_the_same_user(monkeypatch, updating):
    from labeling_tool import auth
    from labeling_tool.ui import login_dialog as ld
    users, opened, deleted = [], [], []

    class _Login:
        def __init__(self, *a, user=None, **k):
            users.append(user)
            self.user = auth.User("admin")
            self.mode, self.base, self.key = ld.MODE_SESSION, "", ""
            self.workspace = type("W", (), {"session_id": len(users)})()
            self.manifest = type("M", (), {"photos": {}})()

        def exec_(self):
            return 1

    class _Window:
        def __init__(self, workspace, *a, **k):
            opened.append(workspace.session_id)
            self.return_to_jobs = len(opened) == 1        # back once, then close

        def show(self):
            pass

        def deleteLater(self):
            deleted.append(len(opened))

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _Login)
    monkeypatch.setattr(app_module, "ViewerMainWindow", _Window)
    monkeypatch.setattr(_FakeApp, "exec_", lambda self: 0, raising=False)
    monkeypatch.setattr(update_ui, "prompt_pending_update", lambda: updating)
    assert app_module.main([]) == 0
    if updating:                                          # the app has to quit
        assert opened == [1]
    else:
        assert opened == [1, 2] and deleted == [1]
        assert users == [None, auth.User("admin")]


# --- the account token: which window gets a client, and with what -------------

SERVER = "https://defect.milespace.co.kr"


def _one_job(monkeypatch, *, user, base, key="", windows=1, expire_first=False):
    """Run main() over `windows` labeling windows of one local job, each
    going back to the job list except the last. Returns (clients, logins):
    the client each window got as {"base", "api_key", "token"} or None, and
    the (user, notice) each login dialog was opened with."""
    from labeling_tool.ui import login_dialog as ld
    clients, logins = [], []

    class _Client:
        def __init__(self, **k):
            self.made = k
            self.auth_expired = expire_first and not clients

    class _Login:
        def __init__(self, *a, user=None, notice=None, **k):
            logins.append((user, notice))
            self.user = user if user is not None else _one_job.user
            self.mode, self.base, self.key = ld.MODE_SESSION, base, key
            self.workspace = type("W", (), {"session_id": 1})()
            self.manifest = type("M", (), {"photos": {}})()

        def exec_(self):
            return 1

    class _Window:
        def __init__(self, workspace, manifest, client, **k):
            clients.append(None if client is None else client.made)
            self.return_to_jobs = len(clients) < windows

        def show(self):
            pass

        def deleteLater(self):
            pass

    _one_job.user = user
    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _Login)
    monkeypatch.setattr(app_module, "ViewerMainWindow", _Window)
    monkeypatch.setattr(app_module, "ViewerApiClient", _Client)
    monkeypatch.setattr(_FakeApp, "exec_", lambda self: 0, raising=False)
    monkeypatch.setattr(update_ui, "prompt_pending_update", lambda: False)
    assert app_module.main([]) == 0
    return clients, logins


def test_the_labeling_window_gets_a_client_with_the_account_token(monkeypatch):
    from labeling_tool import auth
    user = auth.User("kim", token="t0k", server=SERVER)
    clients, _ = _one_job(monkeypatch, user=user, base=SERVER)
    assert clients == [{"base_url": SERVER, "api_key": "", "token": "t0k"}]


def test_the_token_is_not_given_to_a_job_of_another_server(monkeypatch):
    from labeling_tool import auth
    user = auth.User("kim", token="t0k", server=SERVER)
    clients, _ = _one_job(monkeypatch, user=user, base="https://old.example.com",
                          key="its-key")
    assert clients == [{"base_url": "https://old.example.com", "api_key": "its-key",
                        "token": None}]


def test_the_local_account_with_a_saved_key_still_uploads(monkeypatch):
    from labeling_tool import auth
    clients, _ = _one_job(monkeypatch, user=auth.User("admin"), base=SERVER, key="old-key")
    assert clients == [{"base_url": SERVER, "api_key": "old-key", "token": None}]


def test_nothing_to_send_means_an_offline_window(monkeypatch):
    from labeling_tool import auth
    clients, _ = _one_job(monkeypatch, user=auth.User("admin"), base="")
    assert clients == [None]


def test_an_expired_sign_in_leads_back_to_the_sign_in_page(monkeypatch):
    """The server answered 401 while labeling: back at the job list the user
    is signed out and told why; the labels are on this PC."""
    from labeling_tool import auth
    user = auth.User("kim", token="t0k", server=SERVER)
    _, logins = _one_job(monkeypatch, user=user, base=SERVER, windows=2, expire_first=True)
    assert logins == [(None, None), (None, "signin_expired")]


def test_a_sign_in_that_did_not_expire_is_kept_between_jobs(monkeypatch):
    from labeling_tool import auth
    user = auth.User("kim", token="t0k", server=SERVER)
    _, logins = _one_job(monkeypatch, user=user, base=SERVER, windows=2)
    assert logins == [(None, None), (user, None)]


def test_an_expired_sign_in_on_the_fetch_screen_leads_back_too(monkeypatch):
    from labeling_tool import auth
    from labeling_tool.ui import login_dialog as ld
    user = auth.User("kim", token="t0k", server=SERVER)
    logins, fetches = [], []

    class _Login:
        def __init__(self, *a, user=None, notice=None, **k):
            logins.append((user, notice))
            self.user = user if user is not None else globals_user[0]
            self.mode, self.base, self.key = ld.MODE_ONLINE, SERVER, ""
            self.workspace = self.manifest = None

        def exec_(self):
            return 1 if len(logins) == 1 else 0           # second time: close

    class _Fetch:
        def __init__(self, **k):
            fetches.append(k)
            self.go_back = True
            self.client = type("C", (), {"auth_expired": True})()

        def exec_(self):
            return 0

    globals_user = [user]
    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _Login)
    monkeypatch.setattr(app_module, "FetchDialog", _Fetch)
    assert app_module.main([]) == 0
    assert fetches == [{"base": SERVER, "key": "", "user": user}]
    assert logins == [(None, None), (None, "signin_expired")]


def test_an_update_started_at_sign_in_ends_the_run(monkeypatch):
    """The dialog closes itself (quit_for_update): no window, exit code 0."""
    class _Login:
        def __init__(self, *a, **k):
            self.user, self.quit_for_update = None, True
            self.workspace = self.manifest = None

        def exec_(self):
            return 0

    monkeypatch.setattr(app_module, "QApplication", _FakeApp)
    monkeypatch.setattr(app_module, "LoginDialog", _Login)
    monkeypatch.setattr(app_module, "ViewerMainWindow",
                        lambda *a, **k: pytest.fail("a window opened"))
    assert app_module.main([]) == 0
