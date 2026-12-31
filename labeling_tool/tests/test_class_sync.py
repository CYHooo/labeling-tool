import pytest
import requests

from labeling_tool.api import class_sync as S
from labeling_tool.api.errors import ViewerApiError
from labeling_tool.core import classes as C

BASE = "https://viewer.example.com"


class _Client:
    def __init__(self, listing=None, error=None, added=None, created=True):
        self.listing, self.error, self.added = listing, error, added
        self.created = created
        self.calls = []

    def list_classes(self):
        self.calls.append("list")
        if self.error:
            raise self.error
        return self.listing

    def add_class(self, names, color):
        self.calls.append(("add", names, color))
        if self.error:
            raise self.error
        return self.added, self.created


_LISTING = {"classes": [
    {"classId": 1, "name": "crack", "kind": "line", "color": "#FF3C3C", "builtin": True},
    {"classId": 2, "name": "spalling", "kind": "area", "color": "#3CE63C", "builtin": True},
    {"classId": 3, "name": "백태", "kind": "area", "color": "#3C8CFF", "builtin": False},
]}


def test_sync_reads_the_server_and_caches_it(tmp_path):
    reg, status = S.sync_classes(_Client(_LISTING), BASE, root=tmp_path)
    assert status == S.SYNC_OK and reg.ids() == [1, 2, 3]
    assert C.load_cached(BASE, root=tmp_path).ids() == [1, 2, 3]


def test_a_server_without_the_class_api_means_builtins_only(tmp_path):
    C.save_cached(BASE, C.ClassRegistry([C.LabelClass(3, "x", "area", "#123456")]), root=tmp_path)
    err = ViewerApiError("HTTP_ERROR", "Not Found", 404)
    reg, status = S.sync_classes(_Client(error=err), BASE, root=tmp_path)
    assert status == S.SYNC_UNSUPPORTED and reg.ids() == [1, 2]


@pytest.mark.parametrize("err", [requests.ConnectionError("down"),
                                 ViewerApiError("S3_ERROR", "boom", 500)])
def test_offline_or_failing_uses_the_cache(tmp_path, err):
    C.save_cached(BASE, C.ClassRegistry([C.LabelClass(3, "x", "area", "#123456")]), root=tmp_path)
    reg, status = S.sync_classes(_Client(error=err), BASE, root=tmp_path)
    assert status == S.SYNC_OFFLINE and reg.ids() == [1, 2, 3]


def test_no_client_uses_the_cache(tmp_path):
    reg, status = S.sync_classes(None, BASE, root=tmp_path)
    assert status == S.SYNC_OFFLINE and reg.ids() == [1, 2]


def test_adding_a_class_updates_and_caches_the_registry(tmp_path):
    added = {"classId": 4, "name": "누수", "names": {"ko": "누수", "zh": "渗水"},
             "kind": "area", "color": "#FFAA00", "builtin": False}
    client = _Client(added=added)
    reg, cls, created = S.add_class_and_cache(
        client, BASE, C.ClassRegistry(can_add=True),
        {"ko": "  누수 ", "zh": "渗水 "}, "#FFAA00", root=tmp_path)
    # trimmed; a language left out goes as "" (the contract's request shape)
    assert client.calls == [("add", {"ko": "누수", "en": "", "zh": "渗水"}, "#FFAA00")]
    assert created and cls.class_id == 4 and reg.ids() == [1, 2, 4] and reg.can_add
    assert C.load_cached(BASE, root=tmp_path).get(4).name_in("zh") == "渗水"


def test_an_existing_class_comes_back_as_not_created(tmp_path):
    existing = {"classId": 3, "name": "백태", "names": {"ko": "백태", "en": "Efflorescence"},
                "kind": "area", "color": "#3C8CFF", "builtin": False}
    reg, cls, created = S.add_class_and_cache(
        _Client(added=existing, created=False), BASE, C.ClassRegistry(),
        {"ko": "새 이름", "en": "efflorescence"}, "#FFAA00", root=tmp_path)
    assert not created and cls.class_id == 3 and cls.color == "#3C8CFF"


@pytest.mark.parametrize("names", [
    {"ko": "   ", "en": "Leak"}, {}, None, {"ko": "가" * 51},
    {"ko": "누수", "zh": "水" * 51}])
def test_bad_names_are_refused_before_the_network(tmp_path, names):
    client = _Client()
    with pytest.raises(ValueError):
        S.add_class_and_cache(client, BASE, C.ClassRegistry(), names, "#FFAA00", root=tmp_path)
    assert client.calls == []


def test_fifty_characters_are_allowed():
    assert S.clean_names({"ko": "가" * 50})["ko"] == "가" * 50


@pytest.mark.parametrize("error, key", [
    (ViewerApiError("NO_CLASS_PERMISSION", "no", 403), "class_add_no_permission"),
    (ViewerApiError("FORBIDDEN", "no", 403, {"reason": "NO_CLASS_PERMISSION"}),
     "class_add_no_permission"),
    (ViewerApiError("CLASS_RETIRED", "retired", 409), "class_add_retired"),
    (ViewerApiError("CLASS_LIMIT_EXCEEDED", "full", 409), "class_add_full"),
    (ViewerApiError("FORBIDDEN", "other", 403), None),
    (ViewerApiError("UNAUTHORIZED", "no token", 401), None),
    (ViewerApiError("VALIDATION", "bad colour", 400), None),
    (requests.ConnectionError("down"), None),
])
def test_refusals_the_user_can_act_on_have_their_own_text(error, key):
    from labeling_tool.core import i18n
    assert S.add_refusal_key(error) == key
    if key:
        for lang in i18n.LANGUAGES:
            assert key in i18n.TRANSLATIONS[lang], (key, lang)


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.ok = status, body, status < 400
        self.reason = ""

    def json(self):
        return self._body


def test_client_methods_follow_the_contract(monkeypatch):
    from labeling_tool.api.client import ViewerApiClient
    seen = []
    cls = {"classId": 4, "name": "누수"}
    answers = [_Resp(201, cls), _Resp(200, cls)]
    c = ViewerApiClient("https://viewer.example.com/", "k")
    monkeypatch.setattr(c._s, "get", lambda url, **kw: seen.append(("GET", url))
                        or _Resp(200, {"classes": []}))
    monkeypatch.setattr(c._s, "post", lambda url, json=None, **kw:
                        seen.append(("POST", url, json)) or answers.pop(0))
    assert c.list_classes() == {"classes": []}
    names = {"ko": "누수", "en": "", "zh": ""}
    assert c.add_class(names, "#FFAA00") == (cls, True)
    assert c.add_class(names, "#FFAA00") == (cls, False), "200: it already existed"
    url = "https://viewer.example.com/api/viewer/classes/"
    assert seen == [("GET", url)] + [("POST", url, {"names": names, "color": "#FFAA00"})] * 2


@pytest.mark.parametrize("status, code", [(401, "UNAUTHORIZED"), (403, "NO_CLASS_PERMISSION"),
                                          (409, "CLASS_RETIRED")])
def test_a_refused_add_raises_with_the_servers_code(monkeypatch, status, code):
    from labeling_tool.api.client import ViewerApiClient
    c = ViewerApiClient("https://viewer.example.com/", token="t")
    monkeypatch.setattr(c._s, "post", lambda url, **kw: _Resp(status, {"error": "x", "code": code}))
    with pytest.raises(ViewerApiError) as info:
        c.add_class({"ko": "누수", "en": "", "zh": ""}, "#FFAA00")
    assert (info.value.http_status, info.value.code) == (status, code)
    assert c.auth_expired == (status == 401)
