"""Background thread that builds upload items AND uploads them, off the UI thread.

Both halves are heavy and must not run on the UI thread:
  * building items reads each Labeling mask (full-res PNG decode) and runs the
    crack metric (skeleton + per-pixel width) — ~1.5s per panorama;
  * uploading does the presigned -> PUT -> register network I/O.
Doing the build on the UI thread froze the window ("not responding") even
though only the network part was threaded. Now the whole job runs here and
reports progress via signals delivered to the GUI thread.
"""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import requests  # noqa: F401 - class sync failures surface as requests errors
from PyQt5.QtCore import QThread, pyqtSignal

from labeling_tool.session import mask_store
from labeling_tool.core.derived_masks import read_file
from labeling_tool.core.mask_codec import decode_layers
from labeling_tool.core.bbox import load_bboxes, load_scale
from labeling_tool.session import naming
from labeling_tool.annotation_payload import build_annotation_item
from labeling_tool.api.uploader import upload_session
from labeling_tool.api.class_sync import SYNC_OFFLINE, sync_classes
from labeling_tool.core.classes import ClassRegistry, CRACK_ID, SPALLING_ID
from labeling_tool.logging_setup import vlog
from labeling_tool.ui.derived_mask_worker import wait_for_derived


class UploadWorker(QThread):
    progress = pyqtSignal(int, int, str)   # (done, total, phase: 'prepare'|'upload')
    done = pyqtSignal(dict)                # upload result (+ 'timestamps')
    error = pyqtSignal(object)             # the exception (shown as plain text)

    def __init__(self, client, *, session_id: int, specs: list,
                 labeling_dir: str, edit_batch_id: str,
                 class_registry: ClassRegistry | None = None,
                 surface_updates=(), deletes=(), parent=None):
        super().__init__(parent)
        self._client = client
        self._session_id = session_id
        self._specs = specs              # [{filename, timestamp, px_per_cm, scale_source}]
        self._labeling_dir = labeling_dir
        self._batch_id = edit_batch_id
        self._class_registry = class_registry or ClassRegistry()
        self._surface_updates = list(surface_updates)
        self._deletes = list(deletes)
        self.unknown_classes: list[int] = []

    @property
    def batch_id(self) -> str:
        return self._batch_id

    def _build_items(self):
        items, cache = [], {}
        total = len(self._specs)
        ldir = Path(self._labeling_dir)
        hdir = ldir.parent / "HighLight"
        rdir = ldir.parent / "Repair15"
        # Classes added on other PCs since this window opened: ask once more,
        # so only ids the server knows go into classAreas (unknown -> 400).
        registry = self._class_registry
        if self._client is not None and hasattr(self._client, "list_classes"):
            synced, status = sync_classes(
                self._client, getattr(self._client, "base_url", ""))
            # ok: the server's list; unsupported (no V5): built-ins only, so
            # stale cached classes are reported as unknown instead of sent.
            # Only offline keeps the registry the window passed in.
            if status != SYNC_OFFLINE:
                registry = synced
        unknown: set[int] = set()
        # Uploading right after drawing: the highlight / 15 cm images of the
        # save just made are still being written.
        wait_for_derived()
        vlog().info("prepare start: %d items", total)
        for i, spec in enumerate(self._specs, start=1):
            fn = spec["filename"]
            ts = spec["timestamp"]
            name = mask_store.mask_name(fn)
            mask_path = ldir / name
            high_path = hdir / name
            rep_path = rdir / name
            if not (mask_path.exists() and high_path.exists() and rep_path.exists()):
                vlog().warning("prepare skip ts=%s: missing mask/high/repair15", ts)
                continue
            t = time.perf_counter()
            raw = cv2.imread(str(mask_path), cv2.IMREAD_UNCHANGED)
            layers = (decode_layers(raw, mask_path=str(mask_path))
                      if raw is not None else {})
            crack, spall = layers.get(CRACK_ID), layers.get(SPALLING_ID)
            extra = {}
            for cid, layer in layers.items():
                if cid in (CRACK_ID, SPALLING_ID):
                    continue
                if cid in registry:
                    extra[cid] = layer
                else:
                    unknown.add(cid)
            boxes = load_bboxes(ldir / mask_store.bbox_name(fn))
            measured = load_scale(ldir / mask_store.bbox_name(fn))
            px = measured if measured else (spec.get("px_per_cm") or 0.0)
            if px <= 0:
                continue
            cache[ts] = {"mask": mask_path.read_bytes(),
                         "high": read_file(high_path),
                         "repair15": read_file(rep_path)}
            item = build_annotation_item(
                timestamp=ts,
                mask_s3_key=naming.mask_s3_key(self._session_id, ts),
                highlight_s3_key=naming.high_s3_key(self._session_id, ts),
                repair15_s3_key=naming.repair15_s3_key(self._session_id, ts),
                px_per_cm=px, scale_source=spec.get("scale_source", "aruco"),
                crack_mask=crack, spalling_mask=spall, boxes=boxes,
                extra_layers=extra)
            items.append(item)
            cm = item["crackMetrics"]
            vlog().info("prepare ts=%s metrics lenMm=%.0f defect=%s "
                        "(%.0f ms) [%d/%d]", ts, cm["lengthMm"], cm["defectType"],
                        (time.perf_counter() - t) * 1000, i, total)
            self.progress.emit(i, total, "prepare")
        self.unknown_classes = sorted(unknown)
        if self.unknown_classes:
            vlog().warning("upload: class ids unknown to the server kept in "
                           "the mask only: %s", self.unknown_classes)
        vlog().info("prepare done: %d items", len(items))
        return items, cache

    def run(self):
        try:
            t0 = time.perf_counter()
            items, cache = self._build_items()
            if not (items or self._surface_updates or self._deletes):
                self.done.emit({"uploaded": 0, "failed": [],
                                "timestamps": [], "batch_id": self._batch_id,
                                "unknown_classes": self.unknown_classes,
                                "deleted_timestamps": [],
                                "surface_timestamps": [],
                                "skipped_timestamps": []})
                return
            result = upload_session(
                self._client, session_id=self._session_id, items=items,
                bytes_for=lambda ts: cache[ts],
                edit_batch_id=self._batch_id,
                progress=lambda d, t: self.progress.emit(d, t, "upload"),
                surface_updates=self._surface_updates, deletes=self._deletes)
            # Read-back verify against the LIVE server (authoritative): confirm
            # each photo's annotation actually persisted, and write a per-photo
            # table the user can review. Uses only V1 — no server changes.
            if items:
                self._verify_upload(items, result)
            # Mark only server-CONFIRMED photos as synced (read-back is the
            # authority; falls back to all if verify couldn't run).
            result["timestamps"] = result.get("confirmed_timestamps",
                                               list(cache.keys()))
            result["batch_id"] = self._batch_id
            result["unknown_classes"] = self.unknown_classes
            vlog().info("upload finished: uploaded=%d failed_batches=%d "
                        "anomalies=%d verify_failures=%d total=%.1fs",
                        result["uploaded"], len(result["failed"]),
                        len(result.get("anomalies", [])),
                        len(result.get("verify_failures", [])),
                        time.perf_counter() - t0)
            self.done.emit(result)
        except Exception as e:  # noqa: BLE001 - surface to UI, never crash thread
            vlog().exception("upload worker error: %s", e)
            self.error.emit(e)

    def _verify_upload(self, items, result):
        """Read back the server state, write a CSV report, and let the read-back
        decide which photos are truly confirmed. Never raises (a verify failure
        must not abort a completed upload)."""
        from labeling_tool.api.verify import verify_registered, write_verify_csv
        # photos the server skipped (deleted by someone else) cannot read back
        gone = set(result.get("skipped_timestamps") or ())
        items = [it for it in items if it["timestamp"] not in gone]
        if not items:
            return
        try:
            verdicts = verify_registered(self._client, self._session_id, items)
        except Exception as e:  # noqa: BLE001 - network/parse; keep upload result
            vlog().warning("UPLOAD VERIFY skipped (read-back failed): %s", e)
            return
        ok = [v for v in verdicts if v["ok"]]
        bad = [v for v in verdicts if not v["ok"]]
        report = Path(self._labeling_dir).parent / (
            "upload_verify_" + time.strftime("%Y%m%d_%H%M%S") + ".csv")
        try:
            write_verify_csv(verdicts, report)
            result["verify_report"] = str(report)
        except Exception as e:  # noqa: BLE001
            vlog().warning("verify report write failed: %s", e)
        result["verify"] = verdicts
        result["verify_failures"] = bad
        result["confirmed_timestamps"] = [v["timestamp"] for v in ok]
        vlog().info("UPLOAD VERIFY: %d/%d photos confirmed on server%s",
                    len(ok), len(verdicts),
                    f"; report={result.get('verify_report')}"
                    if result.get("verify_report") else "")
        for v in bad:
            vlog().warning("  verify FAIL ts=%s num=%s: %s",
                           v["timestamp"], v.get("reportPhotoNum"),
                           "; ".join(v["reasons"]))
