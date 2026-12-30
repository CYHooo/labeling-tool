"""Sign-in: one Authenticator interface; the development one accepts only
admin / admin until a server account system replaces it."""
import pytest

from labeling_tool import auth


def test_dev_account_signs_in():
    user = auth.DevAuthenticator().login("admin", "admin")
    assert user == auth.User("admin")


@pytest.mark.parametrize("uid,pw", [("admin", "wrong"), ("someone", "admin"), ("", ""), ("admin", "")])
def test_anything_else_is_refused(uid, pw):
    with pytest.raises(auth.AuthError):
        auth.DevAuthenticator().login(uid, pw)


def test_surrounding_spaces_in_the_id_are_ignored_but_not_in_the_password():
    assert auth.DevAuthenticator().login("  admin ", "admin").user_id == "admin"
    with pytest.raises(auth.AuthError):
        auth.DevAuthenticator().login("admin", " admin")


def test_the_app_asks_the_server_first():
    assert isinstance(auth.default_authenticator(), auth.ServerAuthenticator)


# ---------------------------------------------------------------- server accounts
import requests

from labeling_tool.api.errors import ViewerApiError


class _Client:
    """A fake Viewer API client: viewer_login answers `answer` (a dict) or
    raises it (an exception)."""

    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, base, key):
        self.calls.append((base, key))
        return self

    def viewer_login(self, uid, pw, device=""):
        self.login_args = (uid, pw)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def _ok(delete=True):
    return {"token": "t0k", "expiresAt": "2026-12-10T21:00:00Z",
            "user": {"id": 1, "username": "kim", "name": "김", "isStaff": delete,
                     "canUseLabelingTool": True, "canDeletePhotos": delete}}


def _api_error(status, reason=None):
    return ViewerApiError("FORBIDDEN" if status == 403 else "X", "m", status,
                          {"reason": reason} if reason else None)


def _login(answer, uid="kim", pw="pw", base="https://srv/", key="k"):
    client = _Client(answer)
    user = auth.ServerAuthenticator(client_factory=client).login(
        uid, pw, base=base, key=key)
    return user, client


def test_a_server_account_signs_in_with_its_delete_permission():
    user, client = _login(_ok())
    assert client.calls == [("https://srv", "k")]
    assert (user.user_id, user.name, user.can_delete_photos) == ("kim", "김", True)
    assert user.token == "t0k" and user.server == "https://srv"


def test_an_account_without_the_delete_permission_cannot_delete():
    user, _ = _login(_ok(delete=False))
    assert user.can_delete_photos is False


def test_the_token_never_shows_in_repr():
    user, _ = _login(_ok())
    assert "t0k" not in repr(user)


def test_a_refused_account_is_a_server_refusal():
    with pytest.raises(auth.ServerSignInRefused) as ei:
        _login(_api_error(401))
    assert ei.value.message_key == "signin_error_server"


def test_an_account_without_the_tool_permission_is_refused():
    with pytest.raises(auth.NoToolPermission) as ei:
        _login(_api_error(403, "NO_LABELING_TOOL_PERMISSION"))
    assert ei.value.message_key == "err_no_tool_permission"


def test_a_server_error_is_reported_as_one():
    with pytest.raises(auth.ServerSignInFailed):
        _login(_api_error(500))


def test_a_server_without_accounts_falls_back_to_the_local_account():
    user, _ = _login(_api_error(404), uid="admin", pw="admin")
    assert user == auth.User("admin") and user.can_delete_photos is False
    with pytest.raises(auth.AuthError):
        _login(_api_error(404), uid="kim", pw="pw")


def test_an_unreachable_server_falls_back_to_the_local_account():
    user, _ = _login(requests.ConnectionError("down"), uid="admin", pw="admin")
    assert user.user_id == "admin" and user.token is None
    with pytest.raises(auth.ServerUnreachable) as ei:
        _login(requests.ConnectionError("down"))
    assert ei.value.message_key == "err_network"


def test_signing_in_needs_no_key():
    """The server takes the ID and password alone; nothing asks for a key."""
    user, client = _login(_ok(), key="")
    assert client.calls == [("https://srv", "")]
    assert user.token == "t0k" and user.server == "https://srv"


def test_a_server_that_still_wants_a_key_refuses_and_nothing_local_applies():
    """Before the server is updated it answers 401 to a sign-in without a
    key. That is an answer, not an outage: the local account does not
    stand in for it."""
    with pytest.raises(auth.ServerSignInRefused):
        _login(_api_error(401), uid="admin", pw="admin", key="")


def test_logout_needs_no_key():
    import threading
    done = threading.Event()
    seen = []

    class Out:
        def __init__(self, base, key):
            seen.append((base, key))

        def viewer_logout(self, token):
            seen.append(token)
            done.set()
    user, _ = _login(_ok(), key="")
    auth.logout(user, client_factory=Out)
    assert done.wait(5)
    assert seen == [("https://srv", ""), "t0k"]


def test_no_server_uses_the_local_account_without_asking():
    client = _Client(_ok())
    user = auth.ServerAuthenticator(client_factory=client).login("admin", "admin")
    assert user.user_id == "admin" and client.calls == []


def test_an_answer_without_a_token_is_refused():
    with pytest.raises(auth.ServerSignInFailed):
        _login({"user": {"username": "kim"}})


def test_an_empty_password_never_reaches_the_server():
    client = _Client(_ok())
    with pytest.raises(auth.AuthError):
        auth.ServerAuthenticator(client_factory=client).login(
            "kim", "", base="https://srv", key="k")
    assert client.calls == []


def test_logout_drops_the_server_token_in_the_background():
    import threading
    done = threading.Event()
    seen = []

    class Out:
        def __init__(self, base, key):
            seen.append((base, key))

        def viewer_logout(self, token):
            seen.append(token)
            done.set()
    user = auth.User("kim", token="t0k", server="https://srv")
    auth.logout(user, "k", client_factory=Out)
    assert done.wait(5)
    assert seen == [("https://srv", "k"), "t0k"]


def test_logout_of_a_local_account_asks_nothing():
    auth.logout(auth.User("admin"), "k", client_factory=lambda *a: 1 / 0)


def test_a_403_for_another_reason_is_not_the_tool_permission():
    with pytest.raises(auth.SignInForbidden) as ei:
        _login(_api_error(403))
    assert ei.value.message_key == "err_forbidden"


def test_a_4xx_is_a_rejection_not_a_server_failure():
    with pytest.raises(auth.ServerSignInRejected) as ei:
        _login(_api_error(400))
    assert ei.value.message_key == "err_request"


def test_logout_uses_the_key_the_token_was_issued_with():
    import threading
    done = threading.Event()
    seen = []

    class Out:
        def __init__(self, base, key):
            seen.append(key)

        def viewer_logout(self, token):
            done.set()
    user, _ = _login(_ok(), key="issued-key")
    auth.logout(user, "typed-later", client_factory=Out)
    assert done.wait(5) and seen == ["issued-key"]


def test_the_token_stays_out_of_the_log(caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    _login(_ok())
    with pytest.raises(auth.ServerSignInRefused):
        _login(_api_error(401))
    assert "t0k" not in caplog.text and "pw" not in caplog.text.split()


def test_an_account_before_its_first_web_sign_in_is_told_so():
    err = ViewerApiError("FIRST_LOGIN_REQUIRED", "m", 403, {"reason": "FIRST_LOGIN_REQUIRED"})
    with pytest.raises(auth.FirstLoginRequired) as ei:
        _login(err)
    assert ei.value.message_key == "signin_first_login"


def test_a_locked_id_is_told_to_wait():
    err = ViewerApiError("TOO_MANY_ATTEMPTS", "m", 429, {"reason": "TOO_MANY_ATTEMPTS"})
    with pytest.raises(auth.TooManyAttempts) as ei:
        _login(err)
    assert ei.value.message_key == "signin_locked"
