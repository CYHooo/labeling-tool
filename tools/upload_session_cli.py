"""Headless upload of a saved local session to EC2 (mirrors ViewerMainWindow._on_upload).

Usage: python -m tools.upload_session_cli <sessionId>

Uploads to the server the job was fetched from (the built-in one for a job
without a recorded server), signed in the same way as the app: it asks for
the ID and password and uses the account token. A key that an older version
saved in labeling_tool/config.json for that server goes along, and is enough
on its own when no ID is entered.

Like the app it sends the areas of the classes added on the server (ids 3
and up) as classAreas: registering replaces them for the photo, so leaving
them out would delete what the server has.
"""

import getpass
import sys
import uuid
from pathlib import Path

import cv2

from labeling_tool.session.workspace import Workspace
from labeling_tool.session.manifest import Manifest
from labeling_tool.session import naming, mask_store
from labeling_tool.core.mask_codec import decode_layers
from labeling_tool.core.bbox import load_bboxes, load_scale
from labeling_tool.annotation_payload import build_annotation_item
from labeling_tool.api import server
from labeling_tool.api.class_sync import registry_for_upload, split_class_layers
from labeling_tool.api.client import ViewerApiClient
from labeling_tool.core.classes import CRACK_ID, SPALLING_ID, load_cached
from labeling_tool.api.uploader import upload_session
from labeling_tool.logging_setup import attach_session_log, vlog
from labeling_tool.ui.dialog_helpers import load_config


def _sign_in(base: str, key: str) -> str | None:
    """The account token for `base`, asked for on the terminal; None when
    no ID is entered (then only a saved key can upload). Never printed."""
    user_id = input(f"ID for {base} (empty: saved key only): ").strip()
    if not user_id:
        return None
    answer = ViewerApiClient(base_url=base, api_key=key).viewer_login(
        user_id, getpass.getpass("Password: "))
    return answer.get("token") if isinstance(answer, dict) else None


def build_items(ws, mf, session_id: int, registry) -> tuple[list, dict, list[int]]:
    """(register items, {timestamp: the three files' bytes}, class ids the
    server does not know) for every photo that has a mask, its derived
    images and a scale. `registry` is what the server knows: the areas of
    its classes go into classAreas; unknown ids stay in the mask only."""
    items, mask_cache, unknown = [], {}, set()
    for fn in mf.filenames_in_order():
        entry = mf.get(fn)
        stem = Path(fn).stem
        name = mask_store.mask_name(fn)
        mask_path = ws.labeling_dir / name
        high_path = ws.highlight_dir / name
        rep_path = ws.repair15_dir / name
        if not (mask_path.exists() and high_path.exists() and rep_path.exists()):
            vlog().warning("skip %s: missing mask/high/repair15", fn)
            print(f"  skip {fn}: missing mask/high/repair15")
            continue
        raw = cv2.imread(str(mask_path), cv2.IMREAD_UNCHANGED)
        layers = decode_layers(raw, mask_path=str(mask_path)) if raw is not None else {}
        extra, not_known = split_class_layers(layers, registry)
        unknown.update(not_known)
        boxes = load_bboxes(ws.labeling_dir / f"{stem}.bbox.json")
        measured = load_scale(ws.labeling_dir / f"{stem}.bbox.json")
        px_per_cm = measured if measured else (entry.px_per_cm or 0.0)
        if px_per_cm <= 0:
            print(f"  skip {fn}: no scale")
            continue
        mask_cache[entry.timestamp] = {
            "mask": mask_path.read_bytes(),
            "high": high_path.read_bytes(),
            "repair15": rep_path.read_bytes()}
        item = build_annotation_item(
            timestamp=entry.timestamp,
            mask_s3_key=naming.mask_s3_key(session_id, entry.timestamp),
            highlight_s3_key=naming.high_s3_key(session_id, entry.timestamp),
            repair15_s3_key=naming.repair15_s3_key(session_id, entry.timestamp),
            px_per_cm=px_per_cm, scale_source=entry.scale_source,
            crack_mask=layers.get(CRACK_ID), spalling_mask=layers.get(SPALLING_ID),
            boxes=boxes, extra_layers=extra)
        items.append(item)
        cm = item["crackMetrics"]
        areas = ", ".join(f"#{a['classId']}={a['pixelCount']}px"
                          for a in item.get("classAreas", []))
        print(f"  #{entry.report_photo_num:<2} ts={entry.timestamp} "
              f"pxPerCm={px_per_cm:.2f} bbox={cm['bboxCount']} "
              f"defect={cm['defectType']} lenMm={cm['lengthMm']:.1f}"
              + (f" classAreas[{areas}]" if areas else ""))
    return items, mask_cache, sorted(unknown)


def main(session_id: int) -> int:
    ws = Workspace.default(session_id)
    mf = Manifest.load(ws.manifest_path)
    # Always the job's own server: a job number means another job elsewhere.
    base = server.normalize(mf.base) or server.SERVER_BASE
    key = server.saved_key(base, load_config())
    token = _sign_in(base, key)
    if not (key or token):
        print("nothing to sign in with: enter an ID, or save a key for this server")
        return 1
    print(f"BASE={base}  sessionId={session_id}")

    log_path = attach_session_log(ws.session_dir)
    vlog().info("=== CLI upload session %s ===", session_id)
    print(f"log -> {log_path}")

    client = ViewerApiClient(base_url=base, api_key=key, token=token)
    registry = registry_for_upload(client, load_cached(base))
    items, mask_cache, unknown = build_items(ws, mf, session_id, registry)
    if unknown:
        # never dropped without a word: the pixels are uploaded in the
        # mask, but the server gets no area for ids it does not know
        ids = ", ".join(f"#{i}" for i in unknown)
        vlog().warning("class ids unknown to the server kept in the mask only: %s", ids)
        print(f"  WARNING: class ids unknown to the server ({ids}): "
              "kept in the mask, no area sent")

    if not items:
        print("nothing to upload")
        return 1

    print(f"\nuploading {len(items)} items …")
    batch_id = str(uuid.uuid4())
    result = upload_session(
        client, session_id=session_id, items=items,
        bytes_for=lambda ts: mask_cache[ts], edit_batch_id=batch_id,
        progress=lambda d, t: print(f"  progress {d}/{t}"))

    if not result["failed"]:
        mf.mark_synced(
            [fn for fn in mf.filenames_in_order()
             if mf.get(fn).timestamp in mask_cache], batch_id=batch_id)
        mf.save(ws.manifest_path)
    print(f"\nuploaded={result['uploaded']}  failed_batches={len(result['failed'])}")
    for f in result["failed"]:
        print("  FAILED:", f["error"][:300])
    return 0 if not result["failed"] else 2


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 18))
