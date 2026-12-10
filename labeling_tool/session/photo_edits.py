"""Local, not-yet-uploaded photo edits kept on the manifest entry: a changed
surface (floor / wall / ceiling). The tool never works out a surface itself;
it shows the server's value or the user's choice.

Deleting photos was taken out of the tool (2026-10-15). The delete mark
(PhotoEntry.delete_pending) and toggle_delete() / deletes() stay as dormant
support only: nothing in the window sets or sends the mark, and a mark left
in an old manifest neither counts as a pending edit nor holds back the
photo's surface change."""

from __future__ import annotations

from labeling_tool.api.edit_fields import SURFACES, normalize_surface, photo_fields


def shown_surface(entry) -> str | None:
    if entry.surface_edit is not None:
        return normalize_surface(entry.surface_edit)
    return normalize_surface(entry.surface)


def set_surface(entry, value: str) -> bool:
    """Record the user's surface choice. Choosing the server's value or the
    already edited value again clears the edit. True if anything changed."""
    if value not in SURFACES:
        raise ValueError(f"unknown surface: {value!r}")
    # Choosing the edited surface again takes the edit back (toggle): with no
    # surface from the server there is no other way to undo a misclick.
    if value == entry.surface_edit:
        entry.surface_edit = None
        return True
    new = None if value == normalize_surface(entry.surface) else value
    if new == entry.surface_edit:
        return False
    entry.surface_edit = new
    return True


def toggle_delete(entry) -> bool:
    entry.delete_pending = not entry.delete_pending
    return entry.delete_pending


def has_pending_edit(entry) -> bool:
    """A local change still to upload (the dormant delete mark is not one)."""
    return entry.surface_edit is not None


def surface_updates(entries) -> list[dict]:
    """Surface changes to send; a photo the server no longer has sends none."""
    return [{"timestamp": int(e.timestamp), "surface": e.surface_edit}
            for e in sorted(entries, key=lambda e: e.timestamp)
            if e.surface_edit is not None
            and not getattr(e, "server_missing", False)]


def deletes(entries) -> list[dict]:
    """Deletes to send; a photo the server no longer has sends none.
    Dormant: the window no longer sends deletes."""
    return [{"timestamp": int(e.timestamp)}
            for e in sorted(entries, key=lambda e: e.timestamp)
            if e.delete_pending and not getattr(e, "server_missing", False)]


# PhotoEntry field -> its key in the server's photo list
_REFRESH_KEYS = {"surface": "surface", "tilt_deg": "tiltDeg", "tilt_source": "tiltSource"}


def apply_photo_refresh(manifest, photos: list[dict], *,
                        full_list: bool = False) -> bool:
    """Take the server's photo numbers and surface fields for the photos the
    manifest has (matched by timestamp). Local edits are left alone. Surface
    fields the entry does not carry are kept. A listed photo is on the
    server, so its server_missing flag is cleared.

    Photos the server did not list are never removed here. With full_list
    (photos is the job's WHOLE list, every page) they are flagged
    server_missing: the server renumbers the photos after a deletion, so a
    deleted photo that kept its old number would show the same
    "<job>-<number>" as the photo that took that number. A partial list (a
    range) or an empty one flags nothing.
    True if anything changed."""
    by_ts = {}
    for p in photos or []:
        if not isinstance(p, dict):
            continue
        ts = p.get("timestamp")
        if isinstance(ts, int) and not isinstance(ts, bool):
            by_ts[ts] = p
    changed = False
    flag_missing = full_list and bool(by_ts)
    for entry in manifest.photos.values():
        p = by_ts.get(int(entry.timestamp))
        if p is None:
            if flag_missing and not getattr(entry, "server_missing", False):
                entry.server_missing = True
                changed = True
            continue
        # A surface field is taken only when the server sent its key (null
        # included): the live server does not send them yet, and a missing
        # key must not wipe a surface the user just uploaded.
        fields = {name: value for name, value in photo_fields(p).items()
                  if _REFRESH_KEYS[name] in p}
        if getattr(entry, "server_missing", False):
            fields["server_missing"] = False
        num = p.get("reportPhotoNum")
        if isinstance(num, int) and not isinstance(num, bool):
            fields["report_photo_num"] = num
        for name, value in fields.items():
            if getattr(entry, name) != value:
                setattr(entry, name, value)
                changed = True
    return changed
