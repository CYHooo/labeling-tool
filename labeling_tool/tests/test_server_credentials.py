"""Which server the tool talks to, and what it may send where: the account
token only to the server that issued it, the key saved by an older version
only to the server it was saved with, and nothing to anybody else."""
import json
from pathlib import Path

import responses

from labeling_tool import auth
from labeling_tool.api import server
from labeling_tool.api.client import ViewerApiClient

BASE = server.SERVER_BASE
OTHER = "https://other.example.com"
PHOTOS = {"sessionId": 43, "offset": 0, "limit": 100, "total": 0, "photos": []}


def _user(base=BASE, token="t0k"):
    return auth.User("kim", token=token, server=base)


def test_the_server_is_built_in_and_public():
    assert server.SERVER_BASE == "https://defect.milespace.co.kr"


def test_no_key_is_written_into_the_program():
    """The repository and the packages are public."""
    text = Path(server.__file__).read_text(encoding="utf-8")
    assert "X-Viewer-Api-Key" not in text and "api_key =" not in text.lower()


def test_same_server_ignores_a_trailing_slash_and_letter_case():
    assert server.same_server("https://A.example.com/", "https://a.example.com")
    assert not server.same_server("https://a.example.com", "https://b.example.com")
    assert not server.same_server("", "")           # no server is not a server


def test_the_saved_key_belongs_to_the_server_it_was_saved_with():
    cfg = {"base": BASE + "/", "apiKey": "old-key"}
    assert server.saved_key(BASE, cfg) == "old-key"
    assert server.saved_key(OTHER, cfg) == ""
    assert server.saved_key(BASE, {}) == ""
    assert server.saved_key(BASE, {"base": BASE, "apiKey": 5}) == ""


def test_the_token_belongs_to_the_server_that_issued_it():
    assert server.token_for(_user(), BASE + "/") == "t0k"
    assert server.token_for(_user(), OTHER) is None
    assert server.token_for(auth.User("admin"), BASE) is None      # local sign-in
    assert server.token_for(None, BASE) is None


@responses.activate
def test_a_signed_in_client_sends_the_token_on_every_request():
    client = server.client_for(BASE, _user(), {})
    responses.add(responses.GET, f"{BASE}/api/viewer/sessions/43/photos/", json=PHOTOS)
    responses.add(responses.GET, f"{BASE}/api/viewer/sessions/", json={"sessions": []})
    responses.add(responses.GET, f"{BASE}/api/viewer/classes/", json={"classes": []})
    responses.add(responses.POST, f"{BASE}/api/viewer/presigned-urls/", json={"urls": []})
    responses.add(responses.POST, f"{BASE}/api/viewer/register-annotations/",
                  json={"status": "saved", "updatedPhotoCount": 0}, status=201)
    client.list_photos(43)
    client.list_sessions()
    client.list_classes()
    client.request_presigned(43, [])
    client.register_annotations(edit_batch_id="b", session_id=43, items=[])
    assert len(responses.calls) == 5
    for call in responses.calls:
        assert call.request.headers["Authorization"] == "Bearer t0k"
        assert "X-Viewer-Api-Key" not in call.request.headers      # none saved


@responses.activate
def test_a_key_saved_for_this_server_still_goes_along():
    """Until the server accepts tokens everywhere, PCs already in use keep
    working with the key they have."""
    client = server.client_for(BASE, _user(), {"base": BASE, "apiKey": "old-key"})
    responses.add(responses.GET, f"{BASE}/api/viewer/sessions/", json={"sessions": []})
    client.list_sessions()
    headers = responses.calls[0].request.headers
    assert headers["X-Viewer-Api-Key"] == "old-key"
    assert headers["Authorization"] == "Bearer t0k"


def test_another_server_gets_neither_the_token_nor_this_servers_key():
    cfg = {"base": BASE, "apiKey": "old-key"}
    assert server.client_for(OTHER, _user(), cfg) is None


@responses.activate
def test_another_server_gets_only_the_key_saved_for_it():
    client = server.client_for(OTHER + "/", _user(), {"base": OTHER, "apiKey": "its-key"})
    responses.add(responses.GET, f"{OTHER}/api/viewer/sessions/", json={"sessions": []})
    client.list_sessions()
    headers = responses.calls[0].request.headers
    assert headers["X-Viewer-Api-Key"] == "its-key"
    assert "Authorization" not in headers


def test_without_token_or_key_there_is_no_client():
    assert server.client_for(BASE, auth.User("admin"), {}) is None
    assert server.client_for("", _user(), {}) is None


@responses.activate
def test_an_upload_to_storage_carries_neither_header():
    """The presigned URL is another host: it must never see the account."""
    client = server.client_for(BASE, _user(), {"base": BASE, "apiKey": "old-key"})
    responses.add(responses.PUT, "https://bucket.s3.example.com/mask.png", status=200)
    client.put_mask("https://bucket.s3.example.com/mask.png", b"png",
                    content_type="image/png", cache_control="max-age=0")
    headers = responses.calls[0].request.headers
    assert "Authorization" not in headers and "X-Viewer-Api-Key" not in headers


@responses.activate
def test_signing_in_needs_no_key_and_carries_no_token():
    client = ViewerApiClient(base_url=BASE)
    responses.add(responses.POST, f"{BASE}/api/viewer/login/", json={"token": "t"})
    client.viewer_login("kim", "pw")
    headers = responses.calls[0].request.headers
    assert "Authorization" not in headers and "X-Viewer-Api-Key" not in headers
    assert json.loads(responses.calls[0].request.body)["username"] == "kim"


@responses.activate
def test_an_expired_token_is_remembered_on_the_client():
    client = server.client_for(BASE, _user(), {})
    assert client.auth_expired is False
    responses.add(responses.GET, f"{BASE}/api/viewer/sessions/", status=401,
                  json={"error": "unauthorized", "code": "UNAUTHORIZED"})
    try:
        client.list_sessions()
    except Exception as exc:  # noqa: BLE001
        assert getattr(exc, "http_status", None) == 401
    assert client.auth_expired is True


@responses.activate
def test_a_key_the_server_no_longer_knows_does_not_block_a_valid_token():
    """Both were sent and the server said 401: once more with the token
    alone, and the stale key is not sent again."""
    client = server.client_for(BASE, _user(), {"base": BASE, "apiKey": "retired"})
    url = f"{BASE}/api/viewer/sessions/"
    responses.add(responses.GET, url, status=401, json={"code": "UNAUTHORIZED"})
    responses.add(responses.GET, url, json={"sessions": [7]})
    responses.add(responses.GET, url, json={"sessions": [7]})
    assert client.list_sessions() == [{"sessionId": 7}]
    assert "X-Viewer-Api-Key" in responses.calls[0].request.headers
    second = responses.calls[1].request.headers
    assert "X-Viewer-Api-Key" not in second and second["Authorization"] == "Bearer t0k"
    assert client.auth_expired is False
    client.list_sessions()
    assert "X-Viewer-Api-Key" not in responses.calls[2].request.headers


@responses.activate
def test_a_401_with_only_one_credential_is_not_asked_twice():
    client = server.client_for(BASE, _user(), {})
    url = f"{BASE}/api/viewer/sessions/"
    responses.add(responses.GET, url, status=401, json={"code": "UNAUTHORIZED"})
    try:
        client.list_sessions()
    except Exception:  # noqa: BLE001
        pass
    assert len(responses.calls) == 1


def test_the_token_is_not_in_the_clients_repr_or_attributes():
    client = server.client_for(BASE, _user(token="very-secret"), {})
    assert "very-secret" not in repr(client)
    assert "very-secret" not in repr(vars(client))
