"""Damage classes of the label mask.

Pixel value = class id: 1 crack (a line), 2 spalling (an area), and classes
added on the server (GET / POST /api/viewer/classes/), ids 3..254, always
areas. The server owns the numbering so every PC and every language means
the same thing by a value; names are for display only and come in Korean
(the official one), English and Chinese. This module keeps a per-server
cache so the tool works offline.

A class in use is never deleted, only retired: its pixels keep their name
and colour, but nothing new can be labelled with it.
"""

from __future__ import annotations

import colorsys
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlparse

from labeling_tool.core.app_paths import user_data_home

CRACK_ID = 1
SPALLING_ID = 2
MAX_CLASS_ID = 254          # 255 stays free: it marks legacy 0/255 binary masks
UNKNOWN_RGB = (150, 150, 150)
# The languages a class is named in. Korean is the official name and stands
# in for a language the class has no name in.
PRIMARY_LANG = "ko"
NAME_LANGS = (PRIMARY_LANG, "en", "zh")
MAX_NAME_LEN = 50
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

# Distinct from crack red, spalling green and the unknown grey.
PALETTE = ("#3C8CFF", "#FFAA00", "#B05CFF", "#00C8C8", "#FF5CC8",
           "#8C6E3C", "#C8C83C", "#5C5CFF", "#FF7F50", "#2E8B57")


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    s = color.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


@dataclass(frozen=True)
class LabelClass:
    class_id: int
    name: str
    kind: str                 # "line" | "area"
    color: str                # "#RRGGBB"
    builtin: bool = False
    # ((language, name), ...) as the server gave them; a tuple keeps the
    # class hashable. Empty for a cache file or server of the older shape,
    # which only had `name`.
    names: tuple = ()
    # Retired on the server: shown where a photo has it, never selectable.
    retired: bool = False

    @property
    def rgb(self) -> tuple[int, int, int]:
        return hex_to_rgb(self.color)

    def name_in(self, lang: str) -> str:
        """The name in `lang`, else the Korean one, else `name`."""
        names = dict(self.names)
        return names.get(lang) or names.get(PRIMARY_LANG) or self.name

    def names_payload(self) -> dict:
        """`names` as the server sends it; Korean is always there."""
        names = dict(self.names)
        names.setdefault(PRIMARY_LANG, self.name)
        return {lang: names[lang] for lang in NAME_LANGS if names.get(lang)}


BUILTIN_CLASSES = (
    LabelClass(CRACK_ID, "crack", "line", "#FF3C3C", True),
    LabelClass(SPALLING_ID, "spalling", "area", "#3CE63C", True),
)
_BUILTIN_I18N = {CRACK_ID: "cat_crack", SPALLING_ID: "cat_spalling"}


class ClassRegistry:
    """The built-in classes plus the server's, by id.

    Classes in use and retired ones are told apart by LabelClass.retired:
    `classes()` / `ids()` are the ones that can be chosen, while `get`,
    `in`, `rgb` and `display_name` know the retired ones too, so their
    pixels keep name and colour and their areas are still uploaded.
    `can_add` is the server's word on whether this account may add one.
    """

    def __init__(self, extra: Iterable[LabelClass] = (), can_add: bool = False):
        by_id = {c.class_id: c for c in BUILTIN_CLASSES}
        for c in extra:
            if c.class_id in (CRACK_ID, SPALLING_ID):
                continue                       # built-ins are fixed
            if 3 <= c.class_id <= MAX_CLASS_ID:
                by_id[c.class_id] = c
        self._by_id = dict(sorted(by_id.items()))
        self.can_add = bool(can_add)

    def classes(self) -> list[LabelClass]:
        """The classes that can be chosen, in list (= number key) order."""
        return [c for c in self._by_id.values() if not c.retired]

    def retired(self) -> list[LabelClass]:
        return [c for c in self._by_id.values() if c.retired]

    def all_classes(self) -> list[LabelClass]:
        return list(self._by_id.values())

    def user_classes(self) -> list[LabelClass]:
        """Everything but the built-ins, retired ones included."""
        return [c for c in self._by_id.values() if not c.builtin]

    def ids(self) -> list[int]:
        return [c.class_id for c in self.classes()]

    def known_ids(self) -> list[int]:
        return list(self._by_id)

    def get(self, cid: int) -> LabelClass | None:
        return self._by_id.get(int(cid))

    def __contains__(self, cid) -> bool:
        """Known to the server, in use or retired."""
        return int(cid) in self._by_id

    def is_selectable(self, cid: int) -> bool:
        c = self.get(cid)
        return c is not None and not c.retired

    def is_retired(self, cid: int) -> bool:
        c = self.get(cid)
        return c is not None and c.retired

    def rgb(self, cid: int) -> tuple[int, int, int]:
        c = self.get(cid)
        return c.rgb if c is not None else UNKNOWN_RGB

    def is_area(self, cid: int) -> bool:
        """Unknown ids (added elsewhere, not synced yet) count as areas."""
        c = self.get(cid)
        return c is None or c.kind == "area"

    def display_name(self, cid: int, tr: Callable[..., str],
                     lang: str | None = None) -> str:
        """The name to show in `lang` (default: the UI language). Crack and
        spalling use the tool's own, agreed translations."""
        if int(cid) in _BUILTIN_I18N:
            return tr(_BUILTIN_I18N[int(cid)])
        c = self.get(cid)
        if c is None:
            return tr("class_unknown", id=int(cid))
        if lang is None:
            from labeling_tool.core.i18n import current_language
            lang = current_language()
        return c.name_in(lang)

    def with_class(self, c: LabelClass) -> "ClassRegistry":
        return ClassRegistry([*self.user_classes(), c], self.can_add)

    def with_can_add(self, can_add: bool) -> "ClassRegistry":
        return ClassRegistry(self.user_classes(), can_add)

    def to_payload(self) -> dict:
        """The cache file: the list response's shape (built-ins included)
        without canAdd, which is asked anew from the server every time."""
        def entry(c: LabelClass) -> dict:
            return {"classId": c.class_id, "name": c.name,
                    "names": c.names_payload(), "kind": c.kind,
                    "color": c.color, "builtin": c.builtin}
        return {"classes": [entry(c) for c in self.classes()],
                "retired": [entry(c) for c in self.retired()]}


def _parse_names(raw) -> tuple:
    if not isinstance(raw, dict):
        return ()
    out = []
    for lang in NAME_LANGS:
        text = raw.get(lang)
        if isinstance(text, str) and text.strip():
            out.append((lang, text.strip()))
    return tuple(out)


def parse_class(d: dict, retired: bool = False) -> LabelClass:
    """One class entry of the list or the add response; ValueError when it
    cannot be used. `name` is the Korean name (all an older server or cache
    file has); `names` adds the other languages."""
    cid = d.get("classId")
    if not isinstance(cid, int) or isinstance(cid, bool):
        raise ValueError(f"bad classId: {cid!r}")
    names = _parse_names(d.get("names"))
    name = str(d.get("name") or "").strip() or dict(names).get(PRIMARY_LANG, "")
    if not name:
        raise ValueError(f"class {cid} has no name")
    kind = d.get("kind") if d.get("kind") in ("line", "area") else "area"
    color = d.get("color") or ""
    if not isinstance(color, str) or not _HEX.match(color):
        color = PALETTE[cid % len(PALETTE)]
    # Only ids 1 / 2 are built in; a server flag on a user id is ignored.
    builtin = cid in (CRACK_ID, SPALLING_ID)
    return LabelClass(cid, name, kind, color.upper(), builtin, names,
                      retired and not builtin)


def _parse_entries(entries, retired: bool) -> list[LabelClass]:
    out = []
    for d in entries if isinstance(entries, list) else ():
        try:
            out.append(parse_class(d, retired))
        except (ValueError, TypeError, AttributeError):
            from labeling_tool.logging_setup import vlog
            vlog().warning("skipping class entry %r", d)
    return out


def parse_classes(payload: dict) -> ClassRegistry:
    """A list response (or our cache, same shape); bad entries are skipped.
    Without `retired` / `canAdd` (an older server or cache): no retired
    classes, and adding is not offered."""
    if not isinstance(payload, dict) or not isinstance(payload.get("classes"), list):
        return ClassRegistry()
    # Retired entries go last: an id listed both ways cannot be chosen.
    return ClassRegistry(
        _parse_entries(payload["classes"], False)
        + _parse_entries(payload.get("retired"), True),
        can_add=payload.get("canAdd") is True)


def cache_dir() -> Path:
    return user_data_home() / "label-classes"


def cache_file(base_url: str, root: Path | None = None) -> Path:
    parsed = urlparse(base_url.strip())
    host = parsed.netloc or parsed.path or "default"
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", host.rstrip("/"))
    return Path(root or cache_dir()) / f"{safe}.json"


def load_cached(base_url: str, root: Path | None = None) -> ClassRegistry:
    try:
        text = cache_file(base_url, root).read_text(encoding="utf-8")
        return parse_classes(json.loads(text))
    except (OSError, ValueError):
        return ClassRegistry()


def save_cached(base_url: str, registry: ClassRegistry,
                root: Path | None = None) -> None:
    path = cache_file(base_url, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(registry.to_payload(), f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def pick_color(registry: ClassRegistry) -> str:
    """The first palette colour not in use; then evenly spread hues."""
    used = {c.color.upper() for c in registry.all_classes()}
    for color in PALETTE:
        if color.upper() not in used:
            return color
    n = len(used)
    while True:
        h = (n * 0.618033988749895) % 1.0
        r, g, b = colorsys.hsv_to_rgb(h, 0.65, 0.95)
        color = "#{:02X}{:02X}{:02X}".format(int(r * 255), int(g * 255), int(b * 255))
        if color not in used and color not in PALETTE:
            return color
        n += 1
