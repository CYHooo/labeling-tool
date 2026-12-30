"""Who is using the tool: the sign-in step in front of the labeling screens.

The login dialog only talks to an `Authenticator`. `ServerAuthenticator`
asks the account sign-in (V-L1) of the built-in server
(labeling_tool.api.server) with the ID and password alone -- no key. The
answer's token is what every later request carries, and the account says
whether it may delete photos.

A server that cannot be reached, or one without accounts (404), falls back
to `DevAuthenticator`: the single account admin / admin -- a placeholder
written into the client, NOT security. It carries no token, so it can only
work on jobs already on this PC (or upload with a key saved earlier), and
never delete photos. That keeps offline work possible. A server that
answers 401 has answered: nothing local stands in for it.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass, field
from typing import Callable, Protocol

import requests

from labeling_tool.api.errors import ViewerApiError
from labeling_tool.logging_setup import vlog


@dataclass(frozen=True)
class User:
    user_id: str
    name: str = ""
    can_delete_photos: bool = False
    # The server account's token: kept in memory only (never written to
    # config.json / ui-settings.json), and out of repr() so it never lands
    # in a log line.
    token: str | None = field(default=None, repr=False, compare=False)
    # The base URL the token belongs to ("" for the local sign-in).
    server: str = ""
    # A key saved by an older version that went along with the sign-in:
    # sent again with the sign-out, for a server that still wants it.
    api_key: str = field(default="", repr=False, compare=False)


class AuthError(Exception):
    """Sign-in refused. `message_key` is the i18n text the dialog shows; the
    message never says whether the ID or the password was wrong."""

    message_key = "signin_error"


class ServerSignInRefused(AuthError):
    """The server refused the ID / password (or, on a server not updated
    yet, the missing key: it answers both the same way)."""

    message_key = "signin_error_server"


class NoToolPermission(AuthError):
    """The account exists but may not use the labeling tool."""

    message_key = "err_no_tool_permission"


class ServerSignInFailed(AuthError):
    """The server failed (5xx, or an answer without a token)."""

    message_key = "err_server"


class ServerSignInRejected(AuthError):
    """The server turned the request down for another reason (4xx)."""

    message_key = "err_request"


class SignInForbidden(AuthError):
    """A 403 that is not about the labeling-tool permission."""

    message_key = "err_forbidden"


class FirstLoginRequired(AuthError):
    """The account has not finished its first web sign-in (password change,
    terms) -- the server refuses tool sign-ins until then."""

    message_key = "signin_first_login"


class TooManyAttempts(AuthError):
    """Too many failed sign-ins: the server locks the ID for a while."""

    message_key = "signin_locked"


class ServerUnreachable(AuthError):
    """No answer from the server, and the local account did not match."""

    message_key = "err_network"


class Authenticator(Protocol):
    def login(self, user_id: str, password: str, *,
              base: str = "", key: str = "") -> User:
        """The signed-in user, or AuthError."""


class DevAuthenticator:
    """The development account only: admin / admin."""

    ACCOUNTS = {"admin": "admin"}

    def login(self, user_id: str, password: str, *,
              base: str = "", key: str = "") -> User:
        uid = (user_id or "").strip()
        if not uid or self.ACCOUNTS.get(uid) != password:
            raise AuthError("incorrect ID or password")
        return User(uid)


def _device_name() -> str:
    try:
        return socket.gethostname()[:100]
    except OSError:
        return ""


def _default_client(base: str, key: str):
    from labeling_tool.api.client import ViewerApiClient
    # (connect, read): a dead server must not freeze the sign-in page long
    return ViewerApiClient(base_url=base, api_key=key, timeout=(5, 10))


class ServerAuthenticator:
    """Server accounts first, the local account where the server has none."""

    def __init__(self, fallback: Authenticator | None = None,
                 client_factory: Callable[[str, str], object] | None = None):
        self._fallback = fallback or DevAuthenticator()
        self._client_factory = client_factory or _default_client

    def login(self, user_id: str, password: str, *,
              base: str = "", key: str = "") -> User:
        uid = (user_id or "").strip()
        base, key = (base or "").strip().rstrip("/"), (key or "").strip()
        if not uid or not password:
            raise AuthError("ID and password are required")
        if not base:
            return self._fallback.login(uid, password)
        try:
            data = self._client_factory(base, key).viewer_login(
                uid, password, device=_device_name())
        except ViewerApiError as e:
            if e.http_status in (404, 405, 501):
                vlog().info("server has no account sign-in (%s): local sign-in",
                            e.http_status)
                return self._fallback.login(uid, password)
            if e.http_status == 401:
                raise ServerSignInRefused("refused by the server") from e
            reason = (e.details or {}).get("reason") if isinstance(e.details, dict) else None
            reason = reason or e.code          # the server sends both; either will do
            if e.http_status == 429 or reason == "TOO_MANY_ATTEMPTS":
                raise TooManyAttempts("sign-in locked") from e
            if e.http_status == 403:
                if reason == "NO_LABELING_TOOL_PERMISSION":
                    raise NoToolPermission("no labeling tool permission") from e
                if reason == "FIRST_LOGIN_REQUIRED":
                    raise FirstLoginRequired("first web sign-in required") from e
                raise SignInForbidden("sign-in forbidden") from e
            if e.http_status >= 500:
                raise ServerSignInFailed(f"sign-in failed: HTTP {e.http_status}") from e
            raise ServerSignInRejected(f"sign-in rejected: HTTP {e.http_status}") from e
        except (requests.RequestException, OSError) as e:
            vlog().warning("sign-in server unreachable (%s): local sign-in", e)
            try:
                return self._fallback.login(uid, password)
            except AuthError:
                raise ServerUnreachable("server unreachable") from e
        return _user_from(data, uid, base, key)


def _user_from(data, uid: str, base: str, key: str = "") -> User:
    user = data.get("user") if isinstance(data, dict) else None
    user = user if isinstance(user, dict) else {}
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise ServerSignInFailed("sign-in answer without a token")
    username = user.get("username") if isinstance(user.get("username"), str) else uid
    name = user.get("name") if isinstance(user.get("name"), str) else ""
    return User(user_id=username or uid, name=name,
                can_delete_photos=user.get("canDeletePhotos") is True,
                token=token, server=base, api_key=key)


def logout(user: User | None, key: str = "",
           client_factory: Callable[[str, str], object] | None = None) -> None:
    """Drop the user's server token, best effort and off the UI thread: a
    slow or unreachable server must not hold up the sign-out. The token is
    all the server needs; a saved key that went with the sign-in goes along
    again (`key` only when the user has none). Closing the app without
    logging out leaves the token to expire on its own."""
    key = (user.api_key if user is not None and user.api_key else key)
    if user is None or not user.token or not user.server:
        return
    import threading
    factory = client_factory or _default_client

    def run():
        try:
            factory(user.server, key).viewer_logout(user.token)
        except Exception as e:  # noqa: BLE001 - best effort only
            vlog().info("server sign-out skipped: %s", type(e).__name__)
    threading.Thread(target=run, daemon=True).start()


def default_authenticator() -> Authenticator:
    return ServerAuthenticator()
