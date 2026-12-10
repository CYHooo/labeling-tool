"""Viewer accounts (API v1.0.17 proposal): sign-in / sign-out, and photo
deletes that carry the account token. Other requests never carry it."""
import json

import pytest
import responses

from labeling_tool.api.client import ViewerApiClient
from labeling_tool.api.errors import ViewerApiError

BASE = "https://api.example.com"
KEY = "test-key"
REGISTER = f"{BASE}/api/viewer/register-annotations/"


def _client():
    return ViewerApiClient(base_url=BASE, api_key=KEY)


@responses.activate
def test_viewer_login_posts_the_account_with_the_viewer_key():
    responses.add(responses.POST, f"{BASE}/api/viewer/login/", status=200,
                  json={"token": "t0k", "expiresAt": "2026-12-10T21:00:00Z",
                        "user": {"id": 1, "username": "kim", "name": "김",
                                 "isStaff": True, "canUseLabelingTool": True,
                                 "canDeletePhotos": True}})
    out = _client().viewer_login("kim", "pw", device="PC-1")
    assert out["token"] == "t0k"
    req = responses.calls[0].request
    assert req.headers["X-Viewer-Api-Key"] == KEY
    assert json.loads(req.body) == {"username": "kim", "password": "pw",
                                    "device": "PC-1"}


@responses.activate
def test_a_server_without_accounts_answers_404():
    responses.add(responses.POST, f"{BASE}/api/viewer/login/", status=404,
                  body="<html>not found</html>")
    with pytest.raises(ViewerApiError) as ei:
        _client().viewer_login("kim", "pw")
    assert ei.value.http_status == 404


@responses.activate
def test_viewer_logout_sends_the_token():
    responses.add(responses.POST, f"{BASE}/api/viewer/logout/", status=204)
    _client().viewer_logout("t0k")
    assert responses.calls[0].request.headers["Authorization"] == "Bearer t0k"


@responses.activate
def test_delete_photos_sends_only_deletes_with_the_token():
    responses.add(responses.POST, REGISTER, status=201,
                  json={"sessionId": 43, "status": "saved", "deleted": [5]})
    out = _client().delete_photos(session_id=43, timestamps=[5],
                                  edit_batch_id="b-1", bearer_token="t0k")
    assert out["deleted"] == [5]
    req = responses.calls[0].request
    assert req.headers["Authorization"] == "Bearer t0k"
    assert json.loads(req.body) == {"editBatchId": "b-1", "sessionId": 43,
                                    "items": [], "deletes": [{"timestamp": 5}]}


@responses.activate
def test_a_plain_upload_carries_no_token():
    responses.add(responses.POST, REGISTER, status=201,
                  json={"sessionId": 43, "status": "saved", "updatedPhotoCount": 0})
    _client().register_annotations(edit_batch_id="b", session_id=43, items=[])
    assert "Authorization" not in responses.calls[0].request.headers


@responses.activate
def test_a_refused_delete_raises_with_its_reason():
    responses.add(responses.POST, REGISTER, status=403,
                  json={"error": "photo deletion requires a delete permission",
                        "code": "FORBIDDEN",
                        "details": {"reason": "NO_DELETE_PERMISSION"}})
    with pytest.raises(ViewerApiError) as ei:
        _client().delete_photos(session_id=43, timestamps=[5],
                                edit_batch_id="b", bearer_token="t")
    assert ei.value.http_status == 403
    assert ei.value.details["reason"] == "NO_DELETE_PERMISSION"
