"""Keep the damage-class list in step with the server.

The server numbers the classes and says whether this account may add one;
the per-server cache (core.classes) lets the tool work offline. A server
without the class API (404) only knows the built-in crack / spalling.
"""

from __future__ import annotations

import requests

from labeling_tool.api.errors import ViewerApiError
from labeling_tool.core.classes import (
    CRACK_ID, SPALLING_ID, MAX_NAME_LEN, NAME_LANGS, PRIMARY_LANG, ClassRegistry, LabelClass, load_cached,
    parse_class, parse_classes, save_cached,
)
from labeling_tool.logging_setup import vlog

SYNC_OK = "ok"
SYNC_UNSUPPORTED = "unsupported"
SYNC_OFFLINE = "offline"

# Why the server refused to add a class -> the i18n key of the plain text.
_ADD_REFUSALS = {
    (403, "NO_CLASS_PERMISSION"): "class_add_no_permission",
    (409, "CLASS_RETIRED"): "class_add_retired",
    (409, "CLASS_LIMIT_EXCEEDED"): "class_add_full",
}


def sync_classes(client, base_url: str, root=None) -> tuple[ClassRegistry, str]:
    if client is None:
        return load_cached(base_url, root), SYNC_OFFLINE
    try:
        payload = client.list_classes()
    except ViewerApiError as e:
        if e.http_status == 404:
            vlog().info("server has no class API: built-in classes only")
            return ClassRegistry(), SYNC_UNSUPPORTED
        vlog().warning("class sync failed: %s", e)
        return load_cached(base_url, root), SYNC_OFFLINE
    except requests.RequestException as e:
        vlog().warning("class sync failed: %s", e)
        return load_cached(base_url, root), SYNC_OFFLINE
    registry = parse_classes(payload)
    try:
        save_cached(base_url, registry, root)
    except OSError as e:
        vlog().warning("class cache not written: %s", e)
    return registry, SYNC_OK


def registry_for_upload(client, fallback: ClassRegistry, root=None) -> ClassRegistry:
    """The classes the server knows right now, asked once more before an
    upload: classes may have been added on other PCs since the list was
    read, and classAreas with an id the server does not know is refused
    (400) for the whole batch.

    ok: the server's list. unsupported (no class API): built-ins only, so
    classes of a stale cache are reported as unknown instead of sent.
    Only offline keeps `fallback`."""
    if client is None or not hasattr(client, "list_classes"):
        return fallback
    synced, status = sync_classes(client, getattr(client, "base_url", ""), root)
    return fallback if status == SYNC_OFFLINE else synced


def split_class_layers(layers: dict, registry: ClassRegistry) -> tuple[dict, list[int]]:
    """The layers of ids 3 and up: ({id: layer} the server knows, [ids it
    does not]). Retired classes are known: their areas are still sent, or
    registering would wipe what the server has for the photo. Unknown ids
    stay in the mask file only."""
    known, unknown = {}, []
    for cid, layer in layers.items():
        if cid in (CRACK_ID, SPALLING_ID):
            continue
        if cid in registry:
            known[cid] = layer
        else:
            unknown.append(cid)
    return known, sorted(unknown)


def clean_names(names: dict) -> dict:
    """The three names as the server takes them: trimmed, "" for a language
    left out. ValueError without a Korean name or past the length limit,
    so neither reaches the network."""
    out = {lang: str((names or {}).get(lang) or "").strip() for lang in NAME_LANGS}
    if not out[PRIMARY_LANG]:
        raise ValueError("the Korean class name is empty")
    if any(len(text) > MAX_NAME_LEN for text in out.values()):
        raise ValueError(f"a class name is longer than {MAX_NAME_LEN}")
    return out


def add_class_and_cache(client, base_url: str, registry: ClassRegistry,
                        names: dict, color: str, root=None
                        ) -> tuple[ClassRegistry, LabelClass, bool]:
    """Returns (the registry with the class, the class, created). Not
    created = the server already had a class of one of these names, in any
    language, and answered with that one."""
    payload, created = client.add_class(clean_names(names), color)
    cls = parse_class(payload)
    updated = registry.with_class(cls)
    try:
        save_cached(base_url, updated, root)
    except OSError as e:
        vlog().warning("class cache not written: %s", e)
    return updated, cls, bool(created)


def add_refusal_key(exc: BaseException) -> str | None:
    """The i18n key for a refusal the user can understand and act on, or
    None (then the general text for a failed request is shown). The code
    is read from the body's `code` or, like the photo-delete refusal, from
    details.reason."""
    if not isinstance(exc, ViewerApiError):
        return None
    details = exc.details if isinstance(exc.details, dict) else {}
    for code in (exc.code, details.get("reason"), details.get("code")):
        key = _ADD_REFUSALS.get((exc.http_status, code))
        if key:
            return key
    return None
