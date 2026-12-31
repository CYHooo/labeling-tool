"""Classes named in three languages, retired classes and canAdd (the
contract of docs/superpowers/specs/2026-12-31-classes-in-three-languages)."""

import json

from labeling_tool.core import classes as C

BASE = "https://viewer.example.com"

# What a server keeping the contract lists. The names are the server's:
# the program holds none of them.
LISTING = {
    "classes": [
        {"classId": 1, "name": "균열", "names": {"ko": "균열", "en": "Crack", "zh": "裂缝"},
         "kind": "line", "color": "#FF3C3C", "builtin": True},
        {"classId": 2, "name": "박리", "names": {"ko": "박리", "en": "Spalling", "zh": "剥落"},
         "kind": "area", "color": "#3CE63C", "builtin": True},
        {"classId": 3, "name": "백태",
         "names": {"ko": "백태", "en": "Efflorescence", "zh": "白华"},
         "kind": "area", "color": "#3C8CFF", "builtin": False},
        {"classId": 4, "name": "누수", "names": {"ko": "누수", "en": "", "zh": "渗水"},
         "kind": "area", "color": "#FFAA00", "builtin": False},
    ],
    "retired": [
        {"classId": 7, "name": "들뜸", "names": {"ko": "들뜸", "en": "Delamination"},
         "kind": "area", "color": "#B05CFF", "builtin": False},
    ],
    "canAdd": True,
}


def _tr(key, **kw):
    return {"cat_crack": "CRACK", "cat_spalling": "SPALLING"}.get(key, f"{key}:{kw}")


def test_a_name_follows_the_language_and_falls_back_to_korean():
    reg = C.parse_classes(LISTING)
    assert reg.display_name(3, _tr, "ko") == "백태"
    assert reg.display_name(3, _tr, "en") == "Efflorescence"
    assert reg.display_name(3, _tr, "zh") == "白华"
    assert reg.display_name(4, _tr, "en") == "누수", "an empty name reads as missing"
    assert reg.display_name(7, _tr, "zh") == "들뜸", "a missing language too"


def test_the_default_language_is_the_one_of_the_ui(monkeypatch):
    from labeling_tool.core import i18n
    reg = C.parse_classes(LISTING)
    for code, name in (("ko", "백태"), ("zh", "白华"), ("en", "Efflorescence")):
        monkeypatch.setattr(i18n, "_current", code)
        assert reg.display_name(3, _tr) == name


def test_crack_and_spalling_keep_the_tools_own_translations():
    reg = C.parse_classes(LISTING)
    assert reg.display_name(1, _tr, "zh") == "CRACK"
    assert reg.display_name(2, _tr, "en") == "SPALLING"


def test_the_old_shape_with_only_a_name_still_reads():
    reg = C.parse_classes({"classes": [
        {"classId": 3, "name": "백태", "kind": "area", "color": "#3C8CFF"}]})
    assert reg.ids() == [1, 2, 3] and reg.retired() == [] and not reg.can_add
    for lang in ("ko", "en", "zh"):
        assert reg.display_name(3, _tr, lang) == "백태"


def test_names_without_a_name_use_the_korean_one():
    cls = C.parse_class({"classId": 3, "names": {"ko": " 백태 ", "zh": "白华"}})
    assert cls.name == "백태" and cls.name_in("zh") == "白华" and cls.name_in("en") == "백태"


def test_names_of_the_wrong_shape_are_ignored():
    cls = C.parse_class({"classId": 3, "name": "백태", "names": ["x"]})
    assert cls.names == () and cls.name_in("en") == "백태"
    cls = C.parse_class({"classId": 3, "name": "백태", "names": {"en": 5, "zh": None}})
    assert cls.name_in("en") == "백태" and cls.name_in("zh") == "백태"


def test_retired_classes_are_known_but_not_selectable():
    reg = C.parse_classes(LISTING)
    assert reg.ids() == [1, 2, 3, 4]
    assert [c.class_id for c in reg.classes()] == [1, 2, 3, 4]
    assert [c.class_id for c in reg.retired()] == [7]
    assert 7 in reg and reg.is_retired(7) and not reg.is_selectable(7)
    assert reg.is_selectable(3) and not reg.is_retired(3)
    assert not reg.is_selectable(9) and not reg.is_retired(9) and 9 not in reg
    assert reg.rgb(7) == (0xB0, 0x5C, 0xFF) and reg.is_area(7)
    assert reg.known_ids() == [1, 2, 3, 4, 7]


def test_a_builtin_is_never_retired_and_a_double_listing_is_retired():
    reg = C.parse_classes({
        "classes": [{"classId": 3, "name": "백태"}],
        "retired": [{"classId": 2, "name": "박리"}, {"classId": 3, "name": "백태"}]})
    assert reg.is_selectable(2) and reg.is_retired(3)


def test_can_add_only_when_the_server_says_true():
    assert C.parse_classes(LISTING).can_add
    for value in (False, None, "true", 1):
        assert not C.parse_classes({**LISTING, "canAdd": value}).can_add
    without = {k: v for k, v in LISTING.items() if k != "canAdd"}
    assert not C.parse_classes(without).can_add


def test_adding_a_class_keeps_retired_ones_and_can_add():
    reg = C.parse_classes(LISTING).with_class(C.LabelClass(5, "철근 노출", "area", "#00C8C8"))
    assert reg.ids() == [1, 2, 3, 4, 5] and reg.is_retired(7) and reg.can_add
    assert not reg.with_can_add(False).can_add
    assert reg.with_can_add(False).known_ids() == [1, 2, 3, 4, 5, 7]


def test_the_cache_keeps_names_and_retired_classes(tmp_path):
    C.save_cached(BASE, C.parse_classes(LISTING), root=tmp_path)
    saved = json.loads(C.cache_file(BASE, tmp_path).read_text(encoding="utf-8"))
    assert "canAdd" not in saved, "asked anew from the server every time"
    assert saved["classes"][2]["name"] == "백태", "older versions read `name`"
    assert saved["classes"][3]["names"] == {"ko": "누수", "zh": "渗水"}
    reg = C.load_cached(BASE, root=tmp_path)
    assert reg.ids() == [1, 2, 3, 4] and reg.is_retired(7) and not reg.can_add
    assert reg.display_name(3, _tr, "zh") == "白华"
    assert reg.display_name(7, _tr, "en") == "Delamination"


def test_a_cache_file_of_the_old_shape_still_loads(tmp_path):
    path = C.cache_file(BASE, tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"classes": [
        {"classId": 1, "name": "crack", "kind": "line", "color": "#FF3C3C", "builtin": True},
        {"classId": 3, "name": "백태", "kind": "area", "color": "#3C8CFF", "builtin": False},
    ]}, ensure_ascii=False), encoding="utf-8")
    reg = C.load_cached(BASE, root=tmp_path)
    assert reg.ids() == [1, 2, 3] and reg.display_name(3, _tr, "en") == "백태"


def test_a_new_colour_avoids_retired_classes_too():
    reg = C.ClassRegistry([C.LabelClass(7, "들뜸", "area", C.PALETTE[0], retired=True)])
    assert C.pick_color(reg) == C.PALETTE[1]
