"""The server the tool works with, and which credentials go where.

The address is built in: users no longer type it. No key is built in, and
none may ever be added here -- the repository and the packages are public,
so anything written into the program can be read by anybody.

Two credentials exist:
  * the account token from the sign-in (auth.User.token). It goes on every
    request, but only to the server that issued it.
  * a key that an older version saved in config.json. It is neither shown
    nor written any more; it keeps going to the server it was saved with,
    so PCs already in use keep working until the server accepts tokens on
    every endpoint.
"""

from __future__ import annotations

SERVER_BASE = "https://defect.milespace.co.kr"


def normalize(base) -> str:
    return base.strip().rstrip("/") if isinstance(base, str) else ""


def same_server(a, b) -> bool:
    """True for two spellings of one address. Two empty addresses are not
    "the same server": nothing may be sent on the strength of that."""
    a, b = normalize(a).lower(), normalize(b).lower()
    return bool(a) and a == b


def saved_key(base, cfg) -> str:
    """The key in `cfg` (config.json's content), only for the server it was
    saved with; "" for every other server."""
    if not isinstance(cfg, dict) or not same_server(cfg.get("base"), base):
        return ""
    key = cfg.get("apiKey")
    return key.strip() if isinstance(key, str) else ""


def token_for(user, base) -> str | None:
    """The user's account token, only for the server that issued it."""
    token = getattr(user, "token", None)
    if token and same_server(getattr(user, "server", ""), base):
        return token
    return None


def client_for(base, user, cfg, **client_args):
    """A client for `base` carrying what this user may send there, or None
    when there is nothing to send: such a job opens offline."""
    base = normalize(base)
    key, token = saved_key(base, cfg), token_for(user, base)
    if not base or not (key or token):
        return None
    from labeling_tool.api.client import ViewerApiClient
    return ViewerApiClient(base_url=base, api_key=key, token=token, **client_args)
