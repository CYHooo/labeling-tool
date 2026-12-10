"""Deletes one photo on the server off the UI thread (API v1.0.17: the DB
rows and the S3 files go for good)."""

from __future__ import annotations

import uuid

from PyQt5.QtCore import QThread, pyqtSignal

from labeling_tool.api.uploader import _confirmed_deletes
from labeling_tool.logging_setup import vlog


class PhotoDeleteWorker(QThread):
    # (timestamp, confirmed): confirmed = the server reports the photo gone
    # (deleted now, or already missing)
    done = pyqtSignal(int, bool)
    error = pyqtSignal(int, object)      # (timestamp, the exception)

    def __init__(self, client, *, session_id: int, timestamp: int, token: str,
                 parent=None):
        super().__init__(parent)
        self._client = client
        self._session_id = session_id
        self._timestamp = int(timestamp)
        self._token = token
        self.edit_batch_id = f"delete-{uuid.uuid4()}"

    def run(self):
        ts = self._timestamp
        try:
            vlog().info("DELETE: photo %s of job %s (editBatchId=%s)",
                        ts, self._session_id, self.edit_batch_id)
            reg = self._client.delete_photos(
                session_id=self._session_id, timestamps=[ts],
                edit_batch_id=self.edit_batch_id, bearer_token=self._token)
            confirmed = ts in _confirmed_deletes(reg, [ts], self.edit_batch_id)
            vlog().info("DELETE: photo %s %s", ts,
                        "deleted" if confirmed else "NOT confirmed by the server")
            self.done.emit(ts, confirmed)
        except Exception as e:  # noqa: BLE001 - surface to the UI, never crash
            vlog().warning("DELETE: photo %s failed: %s", ts, e)
            self.error.emit(ts, e)
