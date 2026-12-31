"""The fake server of the end-to-end tests keeps the class contract
(design 2026-12-31, section 2): a fake that drifted would prove nothing."""
import pytest

from labeling_tool.api.errors import ViewerApiError
from labeling_tool.tests import fake_viewer_server as F

_COLOR = "#FF5CC8"


def _names(ko, en="", zh=""):
    return {"ko": ko, "en": en, "zh": zh}


def test_the_list_has_builtins_seeded_classes_and_can_add_by_account():
    server = F.FakeViewerServer()
    listing = server.client(F.STAFF_TOKEN).list_classes()
    assert [c["classId"] for c in listing["classes"]] == [1, 2, 3, 4, 5, 6]
    assert listing["classes"][2] == {
        "classId": 3, "name": "백태", "names": {"ko": "백태", "en": "Efflorescence", "zh": "白华"},
        "kind": "area", "color": "#3C8CFF", "builtin": False}
    assert listing["retired"] == [] and listing["canAdd"] is True
    assert server.client(F.LABELER_TOKEN).list_classes()["canAdd"] is False
    assert server.client(api_key=F.API_KEY).list_classes()["canAdd"] is False
    with pytest.raises(ViewerApiError) as info:
        server.client().list_classes()
    assert info.value.http_status == 401


def test_adding_gives_the_next_number_and_a_same_name_gives_the_same_class():
    server = F.FakeViewerServer()
    staff = server.client(F.STAFF_TOKEN)
    made, created = staff.add_class(_names("곰팡이", "Mold", "霉斑"), _COLOR)
    assert created and made["classId"] == 7 and made["name"] == "곰팡이"
    assert made["names"] == {"ko": "곰팡이", "en": "Mold", "zh": "霉斑"}
    # any language, without spaces and case: the same class, HTTP 200
    for names in (_names("  곰 팡 이 "), _names("새 이름", "MOLD"), _names("霉斑"),
                  _names("다른 이름", zh="mold")):
        again, created = staff.add_class(names, "#123456")
        assert not created and again == made
    assert sorted(server.classes) == [1, 2, 3, 4, 5, 6, 7]


def test_who_may_add():
    server = F.FakeViewerServer()
    for client, status, code in (
            (server.client(F.LABELER_TOKEN), 403, "NO_CLASS_PERMISSION"),
            (server.client(api_key=F.API_KEY), 401, "UNAUTHORIZED")):
        with pytest.raises(ViewerApiError) as info:
            client.add_class(_names("곰팡이"), _COLOR)
        assert (info.value.http_status, info.value.code) == (status, code)
    assert sorted(server.classes) == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize("names, color", [
    (_names(""), _COLOR), (_names("", "Mold"), _COLOR), (_names("가" * 51), _COLOR),
    (_names("곰팡이", "x" * 51), _COLOR), (_names("곰팡이"), "pink"), (None, _COLOR)])
def test_bad_requests_are_400(names, color):
    server = F.FakeViewerServer()
    with pytest.raises(ViewerApiError) as info:
        server.client(F.STAFF_TOKEN).add_class(names, color)
    assert info.value.http_status == 400


def test_the_older_request_shape_is_the_korean_name():
    server = F.FakeViewerServer()
    client = server.client(F.STAFF_TOKEN)
    resp = client._post(f"{F.BASE}/api/viewer/classes/",
                        json={"name": "곰팡이", "color": _COLOR}, timeout=5)
    assert resp.status_code == 201 and resp.json()["names"] == {"ko": "곰팡이"}


def test_retired_classes_keep_their_number_and_block_their_name():
    server = F.FakeViewerServer()
    staff = server.client(F.STAFF_TOKEN)
    server.retire(4)
    listing = staff.list_classes()
    assert [c["classId"] for c in listing["classes"]] == [1, 2, 3, 5, 6]
    assert [c["classId"] for c in listing["retired"]] == [4]
    with pytest.raises(ViewerApiError) as info:
        staff.add_class(_names("새 누수", "water leakage"), _COLOR)
    assert (info.value.http_status, info.value.code) == (409, "CLASS_RETIRED")
    server.retire(6)
    made, created = staff.add_class(_names("곰팡이"), _COLOR)
    assert created and made["classId"] == 7, "a retired number is never given out again"


def test_the_limit_is_409():
    server = F.FakeViewerServer()
    staff = server.client(F.STAFF_TOKEN)
    for cid in range(7, F.MAX_CLASS_ID + 1):
        server.classes[cid] = server._entry(cid, {"ko": f"종류 {cid}"}, _COLOR)
    with pytest.raises(ViewerApiError) as info:
        staff.add_class(_names("하나 더"), _COLOR)
    assert (info.value.http_status, info.value.code) == (409, "CLASS_LIMIT_EXCEEDED")


def _item(ts, areas=None):
    item = {"timestamp": ts, "maskS3Key": "m", "highlightS3Key": "h", "repair15S3Key": "r",
            "pxPerCm": 1.0, "repairAreas": [], "crackMetrics": {}}
    if areas is not None:
        item["classAreas"] = areas
    return item


def test_register_replaces_class_areas_and_refuses_unknown_ids():
    server = F.FakeViewerServer()
    server.add_photo(45, 1, 1, 1.0)
    client = server.client(F.LABELER_TOKEN)
    area = {"classId": 3, "areaMm2": 400.0, "pixelCount": 4}

    def register(batch, areas):
        return client.register_annotations(
            edit_batch_id=batch, session_id=45, items=[_item(1, areas)])
    assert register("a", [area])["updatedPhotoCount"] == 1
    assert server.photos[45][1]["classAreas"] == [area]
    with pytest.raises(ViewerApiError) as info:
        register("b", [{"classId": 9, "areaMm2": 1.0, "pixelCount": 1}])
    assert info.value.http_status == 400
    assert server.photos[45][1]["classAreas"] == [area], "a refused batch changes nothing"
    server.retire(3)
    register("c", [area])                         # a retired id is still accepted
    register("d", None)                           # no field: no added classes
    assert server.photos[45][1]["classAreas"] == []
