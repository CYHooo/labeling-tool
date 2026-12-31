"""A viewer server in memory that keeps the class contract of
docs/superpowers/specs/2026-12-31-classes-in-three-languages-design.md
(section 2), for end-to-end tests of the real client, sync, add dialog and
upload. It is plugged into a ViewerApiClient as a requests transport
adapter, so headers, JSON bodies and status codes go through the same code
as against a real server; no socket is opened.

test_fake_viewer_server.py checks that this fake itself keeps the contract.
"""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

import requests
from requests.adapters import BaseAdapter

BASE = "https://viewer.fake.test"
S3 = "https://s3.fake.test"
STAFF_TOKEN = "token-staff"
LABELER_TOKEN = "token-labeler"        # an outside labeler: may only choose
API_KEY = "key-only"
MAX_NAME_LEN = 50
MAX_CLASS_ID = 254
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

_BUILTIN = [
    {"classId": 1, "name": "균열", "names": {"ko": "균열", "en": "Crack", "zh": "裂缝"},
     "kind": "line", "color": "#FF3C3C", "builtin": True},
    {"classId": 2, "name": "박리", "names": {"ko": "박리", "en": "Spalling", "zh": "剥落"},
     "kind": "area", "color": "#3CE63C", "builtin": True},
]
# The classes the real server is seeded with.
SEEDED = [
    (3, {"ko": "백태", "en": "Efflorescence", "zh": "白华"}, "#3C8CFF"),
    (4, {"ko": "누수", "en": "Water leakage", "zh": "渗水"}, "#FFAA00"),
    (5, {"ko": "철근 노출", "en": "Exposed rebar", "zh": "钢筋外露"}, "#B05CFF"),
    (6, {"ko": "타일 탈락", "en": "Tile detachment", "zh": "瓷砖脱落"}, "#00C8C8"),
]


def _key(name: str) -> str:
    """Names are the same when they match without spaces and case."""
    return "".join(str(name).split()).casefold()


class FakeViewerServer(BaseAdapter):
    def __init__(self, seeded=SEEDED):
        super().__init__()
        self.classes: dict[int, dict] = {c["classId"]: dict(c) for c in _BUILTIN}
        self.retired: dict[int, dict] = {}
        for cid, names, color in seeded:
            self.classes[cid] = self._entry(cid, names, color)
        self.accounts = {STAFF_TOKEN: {"staff": True}, LABELER_TOKEN: {"staff": False}}
        self.photos: dict[int, dict[int, dict]] = {}      # session -> timestamp -> photo
        self.objects: dict[str, bytes] = {}               # S3 key -> bytes
        self.batches: dict[str, dict] = {}                # editBatchId -> response
        self.requests: list[tuple[str, str, int]] = []    # (method, path, status)

    # ---- test set-up ----------------------------------------------
    def client(self, token: str | None = None, api_key: str = ""):
        from labeling_tool.api.client import ViewerApiClient
        client = ViewerApiClient(BASE, api_key=api_key, token=token)
        client._s.mount(BASE, self)
        return client

    def add_photo(self, session_id: int, timestamp: int, num: int, px_per_cm: float):
        self.photos.setdefault(session_id, {})[timestamp] = {
            "timestamp": timestamp, "photoId": 1000 + num, "reportPhotoNum": num,
            "pxPerCm": px_per_cm, "highlightS3Key": None, "repair15S3Key": None,
            "crackMetrics": {"metricsSource": "ai"}}

    def retire(self, cid: int) -> None:
        self.retired[cid] = self.classes.pop(cid)

    def put_object(self, url: str, data: bytes, headers: dict) -> requests.Response:
        """Stands in for requests.put to a presigned URL. S3 is another
        host: it must see neither the key nor the account token."""
        assert url.startswith(S3 + "/"), url
        assert not {"authorization", "x-viewer-api-key"} & {h.lower() for h in headers}
        self.objects[urlparse(url).path.lstrip("/")] = bytes(data)
        resp = requests.Response()
        resp.status_code = 200
        return resp

    # ---- transport ------------------------------------------------
    def close(self):
        pass

    def send(self, request, **kwargs):
        path = urlparse(request.url).path
        body = json.loads(request.body) if request.body else {}
        status, payload = self._route(request.method, path, request, body)
        self.requests.append((request.method, path, status))
        resp = requests.Response()
        resp.status_code = status
        resp._content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        resp.headers["Content-Type"] = "application/json"
        resp.url, resp.request = request.url, request
        resp.reason = "OK" if status < 400 else "Error"
        return resp

    def _account(self, request) -> dict | None:
        auth = request.headers.get("Authorization", "")
        return self.accounts.get(auth[len("Bearer "):]) if auth.startswith("Bearer ") else None

    def _route(self, method, path, request, body):
        account = self._account(request)
        has_key = request.headers.get("X-Viewer-Api-Key") == API_KEY
        if account is None and not has_key:
            return _error(401, "UNAUTHORIZED", "sign in")
        if path == "/api/viewer/classes/":
            if method == "GET":
                return 200, {"classes": list(self.classes.values()),
                             "retired": list(self.retired.values()),
                             "canAdd": bool(account and account["staff"])}
            return self._add_class(account, body)
        if path == "/api/viewer/presigned-urls/":
            return self._presign(body)
        if path == "/api/viewer/register-annotations/":
            return self._register(body)
        match = re.fullmatch(r"/api/viewer/sessions/(\d+)/photos/", path)
        if match and method == "GET":
            query = parse_qs(urlparse(request.url).query)
            photos = sorted(self.photos.get(int(match.group(1)), {}).values(),
                            key=lambda p: p["reportPhotoNum"])
            offset = int(query.get("offset", ["0"])[0])
            limit = int(query.get("limit", ["100"])[0])
            return 200, {"total": len(photos), "photos": photos[offset:offset + limit]}
        return _error(404, "NOT_FOUND", path)

    # ---- classes --------------------------------------------------
    @staticmethod
    def _entry(cid, names, color):
        return {"classId": cid, "name": names["ko"],
                "names": {k: v for k, v in names.items() if v},
                "kind": "area", "color": color.upper(), "builtin": False}

    def _add_class(self, account, body):
        if account is None:                       # a key alone cannot add
            return _error(401, "UNAUTHORIZED", "a sign-in is needed")
        if not account["staff"]:
            return _error(403, "NO_CLASS_PERMISSION", "staff only")
        names = body.get("names")
        if names is None and "name" in body:      # the older request shape
            names = {"ko": body["name"]}
        if not isinstance(names, dict):
            return _error(400, "VALIDATION_ERROR", "names")
        names = {lang: str(names.get(lang) or "").strip() for lang in ("ko", "en", "zh")}
        color = body.get("color")
        if (not names["ko"] or any(len(n) > MAX_NAME_LEN for n in names.values())
                or not isinstance(color, str) or not _HEX.match(color)):
            return _error(400, "VALIDATION_ERROR", "names / color")
        wanted = {_key(n) for n in names.values() if n}

        def same(entry):
            return wanted & {_key(n) for n in [entry["name"], *entry["names"].values()]}
        for entry in self.classes.values():
            if same(entry):
                return 200, entry                 # any language: the same class
        if any(same(entry) for entry in self.retired.values()):
            return _error(409, "CLASS_RETIRED", "a retired class has this name")
        used = set(self.classes) | set(self.retired)      # ids are never reused
        cid = max(used) + 1
        if cid > MAX_CLASS_ID:
            return _error(409, "CLASS_LIMIT_EXCEEDED", "no id left")
        self.classes[cid] = self._entry(cid, names, color)
        return 201, self.classes[cid]

    # ---- upload ---------------------------------------------------
    def _presign(self, body):
        session = body["sessionId"]
        urls = []
        for f in body["files"]:
            if f["timestamp"] not in self.photos.get(session, {}):
                return _error(404, "PHOTO_NOT_FOUND", "no such photo",
                              {"timestamp": f["timestamp"]})
            key = f"sessions/{session}/{f['filename']}"
            urls.append({"filename": f["filename"], "s3Key": key,
                         "presignedUrl": f"{S3}/{key}",
                         "cacheControl": "max-age=0, must-revalidate"})
        return 200, {"urls": urls}

    def _register(self, body):
        batch = body["editBatchId"]
        if batch in self.batches:                 # idempotent: nothing reprocessed
            return 200, self.batches[batch]
        photos = self.photos.get(body["sessionId"], {})
        known = set(self.classes) | set(self.retired)     # retired ids still accepted
        for item in body.get("items", []):
            for area in item.get("classAreas", []):
                if area["classId"] not in known or area["classId"] < 3:
                    return _error(400, "VALIDATION_ERROR",
                                  f"unknown classId {area['classId']}")
        updated = 0
        for item in body.get("items", []):
            photo = photos.get(item["timestamp"])
            if photo is None:
                continue
            photo.update(
                maskS3Key=item["maskS3Key"], highlightS3Key=item["highlightS3Key"],
                repair15S3Key=item["repair15S3Key"], pxPerCm=item["pxPerCm"],
                crackMetrics={**item["crackMetrics"], "metricsSource": "user_edit"},
                repairAreas=item["repairAreas"],
                # replaced as a whole; no field = no added classes
                classAreas=list(item.get("classAreas", [])))
            updated += 1
        self.batches[batch] = {"status": "saved", "updatedPhotoCount": updated}
        return 200, self.batches[batch]


def _error(status, code, message, details=None):
    body = {"error": message, "code": code}
    if details:
        body["details"] = details
    return status, body
