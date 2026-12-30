"""Failed requests show plain text, never the raw error."""
import pytest
import requests

from labeling_tool.api import error_text as et
from labeling_tool.api.errors import ViewerApiError


def _api(status, reason=None):
    return ViewerApiError("CODE", "raw server text", status,
                          {"reason": reason} if reason else {})


@pytest.mark.parametrize("exc,action,key", [
    (_api(401), et.ACTION_SIGN_IN, "signin_error_server"),
    (_api(401), et.ACTION_DELETE, "err_session_expired"),
    # no key is typed any more: a 401 always means "sign in again"
    (_api(401), et.ACTION_OTHER, "err_session_expired"),
    (_api(403, "NO_LABELING_TOOL_PERMISSION"), et.ACTION_SIGN_IN, "err_no_tool_permission"),
    (_api(403, "NO_DELETE_PERMISSION"), et.ACTION_OTHER, "err_no_delete_permission"),
    (_api(403), et.ACTION_DELETE, "err_no_delete_permission"),
    (_api(403), et.ACTION_OTHER, "err_forbidden"),
    (_api(500), et.ACTION_OTHER, "err_server"),
    (_api(409), et.ACTION_OTHER, "err_request"),
    (requests.ConnectionError("x"), et.ACTION_OTHER, "err_network"),
    (requests.Timeout("x"), et.ACTION_DELETE, "err_network"),
    (ValueError("x"), et.ACTION_OTHER, "err_unknown"),
    (FileNotFoundError("mask.png"), et.ACTION_OTHER, "err_disk"),
    (PermissionError("x"), et.ACTION_OTHER, "err_disk"),
    (ConnectionRefusedError("x"), et.ACTION_OTHER, "err_network"),
    (ViewerApiError("S3_PUT_FAILED", "AccessDenied", 403), et.ACTION_OTHER, "err_server"),
])
def test_each_failure_has_its_text(exc, action, key):
    assert et.error_key(exc, action) == key


def test_the_message_is_the_translation_not_the_raw_error():
    shown = et.user_message(_api(401), lambda k: f"<{k}>", et.ACTION_DELETE)
    assert shown == "<err_session_expired>"
    assert "401" not in shown and "raw server text" not in shown


def test_every_key_exists_in_every_language():
    from labeling_tool.core.i18n import TRANSLATIONS
    keys = {"signin_error_server", "err_session_expired",
            "err_no_tool_permission", "err_no_delete_permission", "err_forbidden",
            "err_server", "err_request", "err_network", "err_unknown", "err_disk"}
    for table in TRANSLATIONS.values():
        assert keys <= set(table)


def test_no_message_asks_for_an_address_or_a_key():
    """Neither is on any screen: asking the user to check them leads nowhere."""
    from labeling_tool.core.i18n import TRANSLATIONS
    for table in TRANSLATIONS.values():
        assert "err_api_key" not in table
        for key in ("signin_error_server", "err_session_expired", "vmw_offline_msg"):
            text = table[key].lower()
            assert "api" not in text and "key" not in text and "url" not in text, (key, text)
            assert "키" not in table[key] and "密钥" not in table[key]
