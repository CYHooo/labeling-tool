"""Background generation of the derived (highlight + repair15) masks.

Runs generate_derived_layers off the UI thread so saving a large image never
freezes the GUI. One job at a time, in the order they were started: a photo
saved twice must end up with the images of the second save. Emits done(token, highlight, repair15)
back to the UI thread, where the controller refreshes the canvas only if the
token still matches the on-screen image.
"""

from __future__ import annotations

from PyQt5.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal

from labeling_tool.core.derived_masks import generate_derived_layers
from labeling_tool.logging_setup import vlog


_pool = QThreadPool()
_pool.setMaxThreadCount(1)


def start_derived(job: QRunnable) -> None:
    _pool.start(job)


def wait_for_derived() -> None:
    """Block until every job started so far has written its files. Anything
    that reads them, or writes them itself, calls this first. Safe from any
    thread: the jobs never need the UI thread to finish."""
    _pool.waitForDone()


class DerivedMaskSignals(QObject):
    done = pyqtSignal(str, object, object)   # token, highlight, repair15|None
    failed = pyqtSignal(str)                 # token: this job wrote nothing usable


class DerivedMaskRunnable(QRunnable):
    def __init__(self, *, layers, px_per_cm,
                 highlight_path, repair15_path, token, signals):
        super().__init__()
        self._layers = layers
        self._px_per_cm = px_per_cm
        self._highlight_path = highlight_path
        self._repair15_path = repair15_path
        self._token = token
        self._signals = signals

    def run(self):
        try:
            hi, r15 = generate_derived_layers(
                self._layers, self._px_per_cm,
                self._highlight_path, self._repair15_path)
            self._signals.done.emit(self._token, hi, r15)
        except Exception as e:  # noqa: BLE001 - never crash the pool thread
            vlog().exception("derived mask worker failed: %s", e)
            self._signals.failed.emit(self._token)
