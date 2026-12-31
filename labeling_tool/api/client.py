"""HTTP client for the 로컬 포토뷰어 API.

Auth: the account token from the sign-in (`Authorization: Bearer`), plus
the X-Viewer-Api-Key an older version saved, when there is one. Which of the
two a server may get is decided in labeling_tool.api.server. All non-2xx
responses are parsed for the common error body {error, code, details} and
re-raised as ViewerApiError.
"""

from __future__ import annotations

import time

import requests

from labeling_tool.api.edit_fields import DELETES_KEY, SURFACE_UPDATES_KEY
from labeling_tool.api.errors import BAD_RESPONSE, ViewerApiError
from labeling_tool.logging_setup import vlog

DEFAULT_TIMEOUT = 30
# register-annotations processes a whole batch (up to 33 photos) server-side,
# which routinely takes longer than the 30s default. Use a generous read
# timeout there so a slow-but-successful server response isn't mistaken for a
# failure (the server may have committed the batch already). (connect, read).
REGISTER_TIMEOUT = (10, 180)


def _is_number(value, convert) -> bool:
    if isinstance(value, bool):
        return False
    try:
        convert(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return True


def _photo_problem(photo) -> str | None:
    """What is wrong with one photo-list entry, or None. Only the numbers the
    tool computes with are checked; all but the timestamp may be null or ""
    (both read as missing)."""
    if not isinstance(photo, dict):
        return f"photo is {type(photo).__name__}, not an object"
    if not _is_number(photo.get("timestamp"), int):
        return f"bad timestamp {photo.get('timestamp')!r}"
    for key, convert in (("photoId", int), ("reportPhotoNum", int), ("pxPerCm", float)):
        if photo.get(key) not in (None, "") and not _is_number(photo[key], convert):
            return f"bad {key} {photo[key]!r}"
    return None


def _checked_photo_page(resp: requests.Response) -> dict:
    """The photo-list page of a 2xx answer. A body of the wrong shape (a login
    page, a changed API) is raised as ViewerApiError here, so every caller
    handles it like any other server failure. The whole page is refused:
    dropping bad entries would silently lose photos."""
    try:
        data = resp.json()
    except ValueError:
        problem = "not JSON"
    else:
        photos = data.get("photos") if isinstance(data, dict) else None
        if isinstance(photos, list):
            problem = next(filter(None, map(_photo_problem, photos)), None)
        else:
            problem = "no photos list"
        if problem is None:
            return data
    vlog().error("bad photo list from the server (%s): %s", problem, resp.text[:200])
    raise ViewerApiError(code=BAD_RESPONSE, message=problem,
                         http_status=resp.status_code)


class _Session(requests.Session):
    """requests drops Authorization when a redirect leads to another host,
    but not a header of our own: the saved key must not travel either."""

    def rebuild_auth(self, prepared_request, response):
        super().rebuild_auth(prepared_request, response)
        if self.should_strip_auth(response.request.url, prepared_request.url):
            prepared_request.headers.pop("X-Viewer-Api-Key", None)


class ViewerApiClient:
    def __init__(self, base_url: str, api_key: str = "",
                 timeout: int = DEFAULT_TIMEOUT, token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # Both live on the session only, so every request to base_url has
        # them and nothing else does (put_mask goes around the session).
        # Not kept as attributes: a client's repr or a debugger dump of it
        # must not show a credential.
        self._s = _Session()
        if api_key:
            self._s.headers["X-Viewer-Api-Key"] = api_key
        if token:
            self._s.headers["Authorization"] = f"Bearer {token}"
        # True once the server answered 401: the token ran out (or the key
        # is no longer valid). app.py then asks for a new sign-in.
        self.auth_expired = False

    # ---- internal -------------------------------------------------
    def _get(self, url: str, **kwargs) -> requests.Response:
        return self._retried_without_key(self._s.get, url, kwargs)

    def _post(self, url: str, **kwargs) -> requests.Response:
        return self._retried_without_key(self._s.post, url, kwargs)

    def _retried_without_key(self, send, url: str, kwargs: dict) -> requests.Response:
        """send(url, **kwargs); a 401 to a request that carried both the
        saved key and the token is asked once more with the token alone.

        How the server treats a wrong key beside a valid token is its own
        business, and the saved key cannot be corrected by the user any
        more. Without this, retiring the key on the server would lock out
        every PC that still has it saved. A 401 is refused before anything
        is processed, so asking again repeats nothing."""
        resp = send(url, **kwargs)
        headers = self._s.headers
        if (getattr(resp, "status_code", None) == 401 and "X-Viewer-Api-Key" in headers
                and ("Authorization" in headers
                     or "Authorization" in (kwargs.get("headers") or {}))):
            # None drops a session header for this one request
            alone = {**(kwargs.get("headers") or {}), "X-Viewer-Api-Key": None}
            again = send(url, **{**kwargs, "headers": alone})
            if getattr(again, "status_code", None) != 401:
                vlog().warning("the saved key is no longer accepted: "
                               "continuing with the account token only")
                del headers["X-Viewer-Api-Key"]
            return again
        return resp

    def _raise_for_error(self, resp: requests.Response) -> None:
        if resp.ok:
            return
        if resp.status_code == 401:
            self.auth_expired = True
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):          # e.g. a proxy's own error body
            body = {}
        vlog().error("API error %s %s: %s", resp.status_code,
                     body.get("code", "HTTP_ERROR"), body.get("error", resp.reason))
        raise ViewerApiError(
            code=body.get("code", "HTTP_ERROR"),
            message=body.get("error", resp.reason or "request failed"),
            http_status=resp.status_code,
            details=body.get("details"),
        )

    # ---- list photos ----------------------------------------------
    def list_photos(self, session_id: int, *, from_num: int | None = None,
                    to_num: int | None = None, offset: int = 0,
                    limit: int = 100) -> dict:
        params: dict = {}
        if from_num is not None and to_num is not None:
            params["fromNum"] = from_num
            params["toNum"] = to_num
        else:
            params["offset"] = offset
            params["limit"] = limit
        url = f"{self.base_url}/api/viewer/sessions/{session_id}/photos/"
        t = time.perf_counter()
        resp = self._get(url, params=params, timeout=self.timeout)
        self._raise_for_error(resp)
        data = _checked_photo_page(resp)
        vlog().info("list_photos session=%s %s -> total=%s photos=%d (%.0f ms)",
                    session_id, params, data.get("total"),
                    len(data["photos"]), (time.perf_counter() - t) * 1000)
        return data

    # ---- presigned URLs -------------------------------------------
    def request_presigned(self, session_id: int, files: list[dict]) -> dict:
        url = f"{self.base_url}/api/viewer/presigned-urls/"
        t = time.perf_counter()
        resp = self._post(
            url, json={"sessionId": session_id, "files": files},
            timeout=self.timeout)
        self._raise_for_error(resp)
        vlog().info("presigned files=%d (%.0f ms)",
                    len(files), (time.perf_counter() - t) * 1000)
        return resp.json()

    # ---- S3 PUT (mask upload) -------------------------------------
    def put_mask(self, presigned_url: str, png_bytes: bytes, *,
                 content_type: str = "image/png",
                 cache_control: str = "max-age=0, must-revalidate") -> None:
        # Direct S3 PUT, around the session on purpose: another host must
        # see neither the key nor the account token. The header values must
        # match what the presigned step echoed back or S3 signature
        # validation fails.
        t = time.perf_counter()
        resp = requests.put(
            presigned_url, data=png_bytes,
            headers={"Content-Type": content_type,
                     "Cache-Control": cache_control},
            timeout=self.timeout)
        vlog().info("PUT mask bytes=%d -> %s (%.0f ms)",
                    len(png_bytes), resp.status_code,
                    (time.perf_counter() - t) * 1000)
        if not resp.ok:
            raise ViewerApiError(
                code="S3_PUT_FAILED",
                message=f"S3 PUT failed: {resp.text[:200]}",
                http_status=resp.status_code)

    # ---- register annotations -------------------------------------
    def register_annotations(self, *, edit_batch_id: str, session_id: int,
                             items: list[dict],
                             surface_updates: list[dict] | None = None,
                             deletes: list[dict] | None = None,
                             bearer_token: str | None = None) -> dict:
        url = f"{self.base_url}/api/viewer/register-annotations/"
        payload = {
            "editBatchId": edit_batch_id,
            "sessionId": session_id,
            "items": items,
        }
        # Only non-empty lists are sent, so a plain mask upload stays
        # byte-identical to what older servers already accept.
        if surface_updates:
            payload[SURFACE_UPDATES_KEY] = surface_updates
        if deletes:
            payload[DELETES_KEY] = deletes
        # A caller's own token (deletes) wins over the session's; they are
        # the same account's in practice.
        extra = ({"headers": {"Authorization": f"Bearer {bearer_token}"}}
                 if bearer_token else {})
        t = time.perf_counter()
        try:
            resp = self._post(url, json=payload, timeout=REGISTER_TIMEOUT, **extra)
        except requests.exceptions.ReadTimeout:
            # register is idempotent (same editBatchId -> 200, no reprocessing),
            # so a slow/lost first response is safe to retry once instead of
            # reporting a false failure for a batch the server may have committed.
            vlog().warning("register read timeout; retrying once "
                           "(idempotent editBatchId=%s)", edit_batch_id)
            resp = self._post(url, json=payload, timeout=REGISTER_TIMEOUT, **extra)
        self._raise_for_error(resp)
        data = resp.json()
        # Log updatedPhotoCount (what the server actually persisted), not just
        # status — a deduped/partial register returns 200 'saved' with
        # updatedPhotoCount < sent, which otherwise looks like a clean success.
        vlog().info("register items=%d -> %s updated=%s (%.0f ms)",
                    len(items), data.get("status"),
                    data.get("updatedPhotoCount"),
                    (time.perf_counter() - t) * 1000)
        return data

    def delete_photos(self, *, session_id: int, timestamps: list[int],
                      edit_batch_id: str, bearer_token: str) -> dict:
        """Delete photos on the server for good (V4 `deletes`, v1.0.17: the
        DB rows and the S3 files). Needs a token of an account allowed to
        delete; 401 / 403 come back as ViewerApiError."""
        return self.register_annotations(
            edit_batch_id=edit_batch_id, session_id=session_id, items=[],
            deletes=[{"timestamp": int(t)} for t in timestamps],
            bearer_token=bearer_token)

    # ---- viewer accounts (v1.0.17 proposal) -----------------------
    def viewer_login(self, username: str, password: str, device: str = "") -> dict:
        """V-L1: an account sign-in -> {token, expiresAt, user{...}}. Needs
        no key on a current server; a saved one still goes along for a
        server that has not been updated. A server without accounts answers
        404 (ViewerApiError)."""
        url = f"{self.base_url}/api/viewer/login/"
        body = {"username": username, "password": password}
        if device:
            body["device"] = device[:100]
        resp = self._post(url, json=body, timeout=self.timeout)
        self._raise_for_error(resp)
        return resp.json()

    def viewer_logout(self, token: str) -> None:
        """V-L2: drop the token on the server (best effort for the caller)."""
        url = f"{self.base_url}/api/viewer/logout/"
        resp = self._post(url, headers={"Authorization": f"Bearer {token}"},
                            timeout=self.timeout)
        self._raise_for_error(resp)

    # ---- session list (endpoint PENDING: assumed contract) --------
    def list_sessions(self) -> list[dict]:
        """List available sessions for the session dropdown.

        ``GET {base}/api/viewer/sessions/`` returns
        ``{"sessions": [{"sessionId": int, "inspectionName": str,
        "photoCount": int}, ...]}``. A bare-int array
        ``{"sessions": [18, 19]}`` is also accepted. Each returned dict is
        normalized to carry an int ``sessionId``; other fields (e.g.
        ``inspectionName``, ``photoCount``) pass through unchanged.
        """
        url = f"{self.base_url}/api/viewer/sessions/"
        t = time.perf_counter()
        resp = self._get(url, timeout=self.timeout)
        self._raise_for_error(resp)
        data = resp.json()
        raw = data.get("sessions", []) if isinstance(data, dict) else data
        out: list[dict] = []
        for item in raw or []:
            if isinstance(item, dict):
                if "sessionId" in item:
                    out.append({**item, "sessionId": int(item["sessionId"])})
            else:
                out.append({"sessionId": int(item)})
        vlog().info("list_sessions -> %d (%.0f ms)",
                    len(out), (time.perf_counter() - t) * 1000)
        return out

    # ---- damage classes -----------------------------------------
    # Short timeout: the labeling window syncs on open and must not hang
    # when the server is unreachable (the cached list is used instead).
    CLASSES_TIMEOUT = (5, 10)

    def list_classes(self) -> dict:
        """{classes, retired, canAdd}; a server without the class API
        answers 404 (ViewerApiError)."""
        url = f"{self.base_url}/api/viewer/classes/"
        resp = self._get(url, timeout=self.CLASSES_TIMEOUT)
        self._raise_for_error(resp)
        return resp.json()

    def add_class(self, names: dict, color: str) -> tuple[dict, bool]:
        """Add a class named {"ko", "en", "zh"} (Korean required). Returns
        (the class, created): 201 is a new class, 200 the existing one that
        already has one of these names in any language."""
        url = f"{self.base_url}/api/viewer/classes/"
        resp = self._post(url, json={"names": names, "color": color},
                          timeout=self.CLASSES_TIMEOUT)
        self._raise_for_error(resp)
        return resp.json(), resp.status_code == 201
