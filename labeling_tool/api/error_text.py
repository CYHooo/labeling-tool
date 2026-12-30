"""Plain-language text for a failed server request.

Message boxes show what happened and what to do, never the raw error
("[401 UNAUTHORIZED] ..." or a traceback); the raw details go to the log.
"""

from __future__ import annotations

import socket

import requests

from labeling_tool.api.errors import BAD_RESPONSE, ViewerApiError
from labeling_tool.logging_setup import vlog

# what the request was for: a 401 means a different thing for each
ACTION_SIGN_IN = "sign_in"      # account sign-in: wrong ID / password
ACTION_DELETE = "delete"        # deleting a photo: a 403 is the delete permission
ACTION_OTHER = "other"

NO_TOOL_PERMISSION = "NO_LABELING_TOOL_PERMISSION"
NO_DELETE_PERMISSION = "NO_DELETE_PERMISSION"


def error_key(exc: BaseException, action: str = ACTION_OTHER) -> str:
    """The i18n key of the text for `exc`."""
    if isinstance(exc, ViewerApiError):
        status = exc.http_status
        if exc.code == BAD_RESPONSE:
            return "err_server"
        if str(exc.code or "").startswith("S3_"):
            # S3 itself refused (e.g. an expired presigned URL answers 403):
            # not the account's permission
            return "err_server"
        reason = (exc.details or {}).get("reason") if isinstance(exc.details, dict) else None
        if status == 401:
            if action == ACTION_SIGN_IN:
                return "signin_error_server"
            # Every other request carries the account token: it ran out.
            # (No key is typed any more, so "check the key" would lead
            # nowhere; a new sign-in is the one thing the user can do.)
            return "err_session_expired"
        if status == 403:
            if reason == NO_TOOL_PERMISSION:
                return "err_no_tool_permission"
            if reason == NO_DELETE_PERMISSION or action == ACTION_DELETE:
                return "err_no_delete_permission"
            return "err_forbidden"
        if status >= 500:
            return "err_server"
        return "err_request"
    # requests' errors are OSErrors too: test them before local disk errors
    if isinstance(exc, requests.RequestException):
        return "err_network"
    if isinstance(exc, (ConnectionError, TimeoutError, socket.gaierror)):
        return "err_network"
    if isinstance(exc, OSError):
        return "err_disk"           # a local file: missing, no permission, disk full
    return "err_unknown"


def user_message(exc: BaseException, tr, action: str = ACTION_OTHER) -> str:
    """The text to show for `exc` (tr = the caller's translate function).
    The raw error is logged here, so callers need not show it."""
    vlog().warning("request failed (%s): %s: %s", action, type(exc).__name__, exc)
    return tr(error_key(exc, action))


def is_permission_refusal(exc: BaseException) -> bool:
    """A 403: the account may not do this (asking again will not help)."""
    return isinstance(exc, ViewerApiError) and exc.http_status == 403
