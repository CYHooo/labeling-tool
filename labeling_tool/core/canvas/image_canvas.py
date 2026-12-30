"""Image canvas widget with zoom/pan and a category-aware brush layer."""

import numpy as np
import cv2
from PyQt5.QtWidgets import QApplication, QWidget
from PyQt5.QtCore import Qt, QPoint, QPointF, pyqtSignal
from PyQt5.QtGui import QPainter, QPen, QColor, QBrush, QPixmap

from labeling_tool.core.constants import BRUSH_DEFAULT_SIZE
from labeling_tool.core.classes import ClassRegistry, CRACK_ID, SPALLING_ID
from labeling_tool.core.derived_masks import outer_contours
from labeling_tool.core.qt_utils import numpy_to_qpixmap
from labeling_tool.core.canvas.viewport import Viewport
from labeling_tool.core.canvas.overlay_painter import paint_layer_overlays
from labeling_tool.core.bbox import BBoxInteraction, paint_bboxes
from labeling_tool.core.canvas.mask_history import MaskHistory
from labeling_tool.core.canvas import fill
from labeling_tool.core.sam.predictor import crop_window, SAM_CROP_PX
from labeling_tool.core.wheel_zoom import wheel_zoom_factor


def _mask_to_origin(m: np.ndarray | None, h: int, w: int) -> np.ndarray:
    """Conform a loaded mask to the origin (stitched) image size.

    A detected/AI mask can differ from its stitched origin by a few pixels;
    every canvas layer (SAM preview, brush, save, overlays) assumes masks match
    the origin, so a mismatch crashes boolean indexing (e.g. commit_sam). Force
    the mask onto (h, w) with nearest-neighbour — label/binary masks must never
    be interpolated. Returns a fresh uint8 array; None -> zeros.
    """
    if m is None:
        return np.zeros((h, w), dtype=np.uint8)
    if m.shape[:2] != (h, w):
        m = cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST)
    return m.astype(np.uint8, copy=True)


class ImageCanvas(QWidget):
    """
    Image canvas with zoom/pan plus a category-aware brush layer.

    The brush layer is the live mask being edited: initialized from the
    detected mask on image load, written back on save.
    """

    mask_edited = pyqtSignal()
    bbox_edited = pyqtSignal()
    measure_completed = pyqtSignal(float)   # pixel distance of the 2-point line
    history_changed = pyqtSignal()          # undo / redo availability changed
    sam_notice = pyqtSignal(str)            # i18n key of a SAM problem to show
    fill_refused = pyqtSignal(str)          # i18n key: why a fill changed nothing
    class_shown = pyqtSignal(int)           # an edit made this hidden class visible

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(600, 400)

        self._pixmap = None
        self.viewport = Viewport()

        # One 0/255 layer per class id (crack 1, spalling 2, user classes 3+).
        self.layers: dict[int, np.ndarray] = {}
        # Undo / redo of mask edits on the current image (cleared on switch).
        self._history = MaskHistory()
        self._edit_before: dict | None = None

        self.current_class_id: int = CRACK_ID
        self.class_registry = ClassRegistry()
        # Classes the user chose not to see. Display only: their layers are
        # edited, saved and uploaded as ever, and stay hidden across photos.
        self.hidden_classes: set[int] = set()
        self.brush_mode: bool = False
        # Within the brush tool: a left click fills a closed region (fill_at)
        # instead of drawing; the right button still erases.
        self.fill_mode: bool = False
        self.brush_size: int = BRUSH_DEFAULT_SIZE
        self._brushing: bool = False
        self._brush_erase: bool = False
        self._brush_last_pt: tuple[int, int] | None = None
        self._mouse_pos_widget: tuple[int, int] | None = None

        # Overlay cache: the (expensive) mask overlay is rebuilt only when the
        # masks or the viewport change, not on every brush-cursor move.
        self._mask_revision: int = 0
        self._overlay_pixmap: QPixmap | None = None
        self._overlay_key = None

        self._panning = False
        self._pan_button = Qt.NoButton
        self._brush_button = Qt.NoButton
        self._pan_start_widget = (0, 0)
        self._pan_start_offset = QPoint(0, 0)

        # ----- bbox state -----
        self.bbox_mode: bool = False
        self.bbox_interaction = BBoxInteraction()
        self._bbox_padding_px: float = 0.0

        # ----- ArUco overlay (display only; never saved to Result) -----
        self._aruco_corners: np.ndarray | None = None

        # ----- manual scale measurement (fallback when ArUco not found) -----
        self.measure_mode: bool = False
        self._measure_points: list[tuple[float, float]] = []   # image coords

        # ----- derived-mask overlays (display-only; default hidden) -----
        self.highlight_mask: np.ndarray | None = None
        self._highlight_halo: np.ndarray | None = None   # ring = highlight - mask
        self.repair15_contours: list | None = None
        self.show_highlight: bool = False
        self.show_repair15: bool = True

        # ----- SAM point selection -----
        self.sam_mode: bool = False
        self.read_only = False      # looked at only: see set_read_only
        self._sam_predictor = None                 # injected; None = unavailable
        self._sam_crack_predictor = None           # for line classes (the crack)
        self._origin_bgr: np.ndarray | None = None  # kept for predictor.set_image
        self._sam_points: list[tuple[int, int]] = []
        self._sam_labels: list[int] = []
        self._sam_preview: np.ndarray | None = None
        self._sam_crop: tuple[int, int, int, int] | None = None
        self._sam_encoded_crop: tuple[int, int, int, int] | None = None  # predictor holds it
        # Selected parts as (x0, y0, mask) patches, never photo-sized masks:
        # every undo step keeps them, and a panorama mask is ~80 MB.
        self._sam_accum: tuple = ()                  # finalized-not-committed parts
        self._sam_current: tuple | None = None       # the current region's patch
        # Unconfirmed point steps, so Ctrl+Z / Ctrl+Y walk SAM clicks like any
        # other edit. Each entry is the state before (undo) / after (redo) one
        # click (see _sam_step_state); the masks are re-predicted.
        self._sam_undo: list[tuple] = []
        self._sam_redo: list[tuple] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_image(self, origin_bgr, crack_mask, spalling_mask):
        """Two-class form of set_image_layers (crack, spalling)."""
        self.set_image_layers(origin_bgr, {CRACK_ID: crack_mask, SPALLING_ID: spalling_mask})

    def set_image_layers(self, origin_bgr: np.ndarray, layers: dict) -> None:
        """Show `origin_bgr` with one 0/255 mask per class id (crack and
        spalling are always present; missing ones start empty)."""
        h, w = origin_bgr.shape[:2]
        self.viewport.set_image_size(w, h)
        self._pixmap = numpy_to_qpixmap(origin_bgr)
        self._origin_bgr = origin_bgr.copy()
        self.viewport.fit_to(self.width(), self.height())

        conformed = {}
        for cid, m in (layers or {}).items():
            if m is not None and m.shape[:2] != (h, w):
                from labeling_tool.logging_setup import vlog
                vlog().warning("loaded class %s layer %s != origin (%d,%d); conformed "
                               "(upstream AI-mask vs stitched-size mismatch)",
                               cid, tuple(m.shape[:2]), h, w)
            conformed[int(cid)] = _mask_to_origin(m, h, w)
        for cid in (CRACK_ID, SPALLING_ID):
            conformed.setdefault(cid, np.zeros((h, w), dtype=np.uint8))
        self.layers = conformed

        self._brushing = False
        self._brush_last_pt = None
        self.bbox_interaction.clear_for_image_switch()
        self._aruco_corners = None    # cleared until caller sets fresh ones
        self._measure_points = []     # stale measurement line off the new image
        self.highlight_mask = None
        self._highlight_halo = None
        self.repair15_contours = None
        self._clear_sam_state()
        self._reset_history()
        self._touch_mask()
        self.update()

    # ----- class layers --------------------------------------------------
    @property
    def brush_mask_crack(self):
        return self.layers.get(CRACK_ID)

    @brush_mask_crack.setter
    def brush_mask_crack(self, m):
        self._set_layer(CRACK_ID, m)

    @property
    def brush_mask_spalling(self):
        return self.layers.get(SPALLING_ID)

    @brush_mask_spalling.setter
    def brush_mask_spalling(self, m):
        self._set_layer(SPALLING_ID, m)

    def _set_layer(self, cid: int, m) -> None:
        if m is None:
            self.layers.pop(cid, None)
        else:
            self.layers[cid] = m

    def set_class_registry(self, registry: ClassRegistry) -> None:
        self.class_registry = registry
        self._touch_mask()
        self.update()

    def _ensure_layer(self, cid: int) -> np.ndarray | None:
        """The layer for `cid`, created empty on first use."""
        if cid not in self.layers:
            ref = self.layers.get(CRACK_ID)
            if ref is None:
                return None
            self.layers[cid] = np.zeros_like(ref)
        return self.layers[cid]

    def _clear_other_areas(self, cid: int, where) -> None:
        """One pixel, one class: an area edit wins over other areas there.
        `where` is a boolean mask or a callable drawing 0 into a layer."""
        if not self.class_registry.is_area(cid):
            return
        for other, layer in self.layers.items():
            if other == cid or other == CRACK_ID or layer is None:
                continue
            # An edit must not take labels away unseen: a hidden class that
            # loses pixels to this one is shown.
            before = np.count_nonzero(layer) if other in self.hidden_classes else 0
            if callable(where):
                where(layer)
            else:
                layer[where] = 0
            if before and np.count_nonzero(layer) != before:
                self._show_for_edit(other)

    def _touch_mask(self):
        """Invalidate the overlay cache after a mask edit."""
        self._mask_revision += 1

    # ----- class visibility (display only) --------------------------------
    def is_class_visible(self, cid: int) -> bool:
        return int(cid) not in self.hidden_classes

    def set_class_visible(self, cid: int, visible: bool) -> None:
        if visible:
            self.hidden_classes.discard(int(cid))
        else:
            self.hidden_classes.add(int(cid))
        self._touch_mask()
        self.update()

    def _show_for_edit(self, cid: int) -> None:
        """An edit of a hidden class starts: show it, or the user would
        draw without seeing anything. class_shown lets the window put its
        toggle back on."""
        if int(cid) in self.hidden_classes:
            self.set_class_visible(cid, True)
            self.class_shown.emit(int(cid))

    def clear(self):
        self._pixmap = None
        self.layers = {}
        self._reset_history()
        self._touch_mask()
        self.update()

    # ------------------------------------------------------------------
    # Undo / redo of mask edits
    # ------------------------------------------------------------------
    def _masks(self) -> dict:
        return self.layers

    def _snapshot(self) -> dict:
        return {k: (m.copy() if m is not None else None) for k, m in self._masks().items()}

    def _begin_mask_edit(self) -> None:
        """Remember the masks before an edit (stroke, SAM commit)."""
        self._edit_before = self._snapshot()

    def _end_mask_edit(self) -> bool:
        """Record what the edit changed (only the changed rectangle);
        True when something did."""
        before, self._edit_before = self._edit_before, None
        if before is not None and self._history.record(before, self._masks()):
            self.history_changed.emit()
            return True
        return False

    def replace_layers(self, layers: dict) -> bool:
        """Put other masks (the AI result) in place of the current ones as
        ONE edit: it is recorded in the history like a stroke, so Ctrl+Z
        brings back what was there, and earlier steps stay. An unconfirmed
        selection is dropped. True when anything changed."""
        if self._pixmap is None or self.read_only:
            return False
        self.finish_brush_stroke()
        self._clear_sam_state()
        h, w = self.viewport.img_h, self.viewport.img_w
        new = {int(cid): _mask_to_origin(m, h, w) for cid, m in (layers or {}).items()}
        # Every layer of either side must exist before the snapshot and
        # after the change: the history only compares layers present in both.
        for cid in new:
            self._ensure_layer(cid)
        self._begin_mask_edit()
        for cid, layer in self.layers.items():
            replacement = new.get(cid)
            if replacement is None:
                layer[:] = 0
            else:
                layer[:] = replacement
        changed = self._end_mask_edit()
        if changed:
            self._touch_mask()
            self.mask_edited.emit()
        self.update()
        return changed

    def _reset_history(self) -> None:
        self._edit_before = None
        self._history.clear()
        self.history_changed.emit()

    def can_undo(self) -> bool:
        return self._history.can_undo()

    def can_redo(self) -> bool:
        return self._history.can_redo()

    def undo(self) -> bool:
        return self._step(self._history.undo)

    def redo(self) -> bool:
        return self._step(self._history.redo)

    def _step(self, apply) -> bool:
        if self.read_only or self._brushing or not apply(self._masks()):
            return False
        self._touch_mask()
        self.mask_edited.emit()
        self.history_changed.emit()
        self.update()
        return True

    def set_read_only(self, on: bool) -> None:
        """A photo that may be looked at but not changed: clicks do nothing
        in any tool and the cursor says so. Zooming (wheel) and moving the
        view (middle button, Ctrl + drag) still work."""
        if on:
            self.finish_brush_stroke()
            self.bbox_interaction.on_release()
            self._mouse_pos_widget = None           # no brush circle
        self.read_only = bool(on)
        if not self._panning:
            self._restore_mode_cursor()
        self.update()

    # Public API for bbox
    def set_bbox_padding_px(self, px: float) -> None:
        self._bbox_padding_px = float(px)

    def set_bbox_mode(self, enabled: bool) -> None:
        self.bbox_mode = bool(enabled)
        if not enabled:
            self.bbox_interaction.in_progress_clicks = []
            self.bbox_interaction.selected_idx = None
            self._restore_mode_cursor()
        self.update()

    # ----- internal scale-aware helpers for bbox handles -----
    def _bbox_hit_tol_image_px(self) -> float:
        """Image-px equivalent of 10 widget px (handle hit radius)."""
        return 10.0 / max(self.viewport.scale, 1e-6)

    def _bbox_rot_offset_image_px(self) -> float:
        """Image-px equivalent of 30 widget px (rotation grip distance)."""
        return 30.0 / max(self.viewport.scale, 1e-6)

    _CURSOR_BY_HANDLE = {
        "tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor,
        "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
        "t":  Qt.SizeVerCursor,   "b":  Qt.SizeVerCursor,
        "l":  Qt.SizeHorCursor,   "r":  Qt.SizeHorCursor,
        "rot": Qt.CrossCursor,
    }

    @property
    def bbox_padding_px(self) -> float:
        return self._bbox_padding_px

    def set_measure_mode(self, enabled: bool) -> None:
        """Enter/leave manual 2-point scale measurement mode."""
        self.measure_mode = bool(enabled)
        self._measure_points = []
        self._restore_mode_cursor()
        self.update()

    def set_sam_predictor(self, predictor, crack=None) -> None:
        """Inject the SAM predictors (None when unavailable): `predictor`
        for area classes, `crack` for line classes (default: the same)."""
        self._sam_predictor = predictor
        self._sam_crack_predictor = crack if crack is not None else predictor

    def _active_sam_predictor(self):
        return (self._sam_predictor
                if self.class_registry.is_area(self.current_class_id)
                else self._sam_crack_predictor)

    def leave_sam_class(self, new_cid: int) -> bool:
        """Call before current_class_id changes to `new_cid`. Lines and areas
        have different models, so going from one to the other first writes the
        unconfirmed selection into the class it was made for; returns True if
        something was written. Between two areas the selection is kept."""
        if (self.class_registry.is_area(new_cid)
                == self.class_registry.is_area(self.current_class_id)):
            return False
        committed = self.commit_sam()
        self._clear_sam_state()
        self.update()
        return committed

    def set_sam_mode(self, enabled: bool) -> None:
        self.sam_mode = bool(enabled)
        if not enabled:
            self._clear_sam_state()
        self.update()

    def _clear_sam_state(self) -> None:
        had_steps = bool(self._sam_undo or self._sam_redo)
        self._sam_points = []
        self._sam_labels = []
        self._sam_preview = None
        self._sam_crop = None
        self._sam_encoded_crop = None
        self._sam_accum = ()
        self._sam_current = None
        self._sam_undo = []
        self._sam_redo = []
        if had_steps:
            self.history_changed.emit()

    def has_sam_preview(self) -> bool:
        return self._sam_preview is not None

    def _sam_add_point(self, ix: int, iy: int, label: int) -> None:
        predictor = self._active_sam_predictor()
        if predictor is None or self._origin_bgr is None:
            return
        # A positive click OUTSIDE the current crop means a NEW region: finalize
        # the current region into the accumulated preview (keeping earlier
        # regions so multiple blocks can be selected together) and re-crop around
        # the new click. Points inside, and negative refinements, stay in-crop.
        self._show_for_edit(self.current_class_id)
        self._sam_undo.append(self._sam_step_state())
        self._sam_redo = []
        if (self._sam_crop is not None and int(label) == 1
                and not self._point_in_crop(int(ix), int(iy))):
            self._finalize_current_region()
        if self._sam_crop is None:
            h, w = self._origin_bgr.shape[:2]
            self._sam_crop = crop_window(h, w, int(ix), int(iy),
                                         getattr(predictor, "crop_px", SAM_CROP_PX))
        self._sam_points.append((int(ix), int(iy)))
        self._sam_labels.append(int(label))
        self._sam_recompute()
        self.history_changed.emit()

    def _sam_step_state(self) -> tuple:
        # patches are never written in place, so keeping references is safe
        return (tuple(self._sam_points), tuple(self._sam_labels),
                self._sam_crop, self._sam_accum)

    def _sam_restore(self, state: tuple) -> None:
        points, labels, self._sam_crop, self._sam_accum = state
        self._sam_points = list(points)
        self._sam_labels = list(labels)
        self._sam_recompute()

    def _sam_encode_crop(self) -> None:
        """Make sure the predictor holds the current crop; an undo/redo can
        move back into a region whose crop is no longer the encoded one."""
        if self._sam_crop is None or self._sam_crop == self._sam_encoded_crop:
            return
        x0, y0, x1, y1 = self._sam_crop
        # a failed encode may leave the predictor half-updated: re-encode next time
        self._sam_encoded_crop = None
        # native-resolution crop -> SAM sees full detail at the click
        QApplication.setOverrideCursor(Qt.WaitCursor)       # about a second
        try:
            self._active_sam_predictor().set_image(self._origin_bgr[y0:y1, x0:x1])
        finally:
            QApplication.restoreOverrideCursor()
        self._sam_encoded_crop = self._sam_crop

    def _point_in_crop(self, ix: int, iy: int) -> bool:
        if self._sam_crop is None:
            return False
        x0, y0, x1, y1 = self._sam_crop
        return x0 <= ix < x1 and y0 <= iy < y1

    def _finalize_current_region(self) -> None:
        """Fold the current region's mask into the accumulated preview and reset
        the current-region state (earlier regions are kept for multi-block select)."""
        if self._sam_current is not None:
            self._sam_accum = (*self._sam_accum, self._sam_current)
        self._sam_points = []
        self._sam_labels = []
        self._sam_crop = None
        self._sam_current = None

    def _render_sam_patches(self, patches) -> np.ndarray | None:
        """The photo-sized preview of (x0, y0, mask) patches; None for none."""
        if not patches:
            return None
        out = np.zeros(self._origin_bgr.shape[:2], np.uint8)
        for x0, y0, mask in patches:
            h, w = mask.shape
            out[y0:y0 + h, x0:x0 + w][mask > 0] = 255
        return out

    def _sam_recompute(self) -> None:
        """Re-predict the current region on its native-res crop, then combine it
        with the accumulated (finalized-but-uncommitted) regions into the preview."""
        current = None
        if self._sam_points and self._sam_crop is not None:
            x0, y0, x1, y1 = self._sam_crop
            cw, ch = x1 - x0, y1 - y0
            crop_pts = [(int(np.clip(px - x0, 0, cw - 1)),
                         int(np.clip(py - y0, 0, ch - 1)))
                        for (px, py) in self._sam_points]
            try:
                self._sam_encode_crop()
                mask_crop = self._active_sam_predictor().predict(
                    crop_pts, self._sam_labels)
                if mask_crop.shape[:2] != (ch, cw):     # defensive: never desync sizes
                    mask_crop = cv2.resize(mask_crop, (cw, ch),
                                           interpolation=cv2.INTER_NEAREST)
                current = (x0, y0, mask_crop)
            except Exception:
                from labeling_tool.logging_setup import vlog
                vlog().exception("SAM predict failed")
                self.sam_notice.emit("sam_failed")
                current = None
        self._sam_current = current
        self._sam_preview = self._render_sam_patches(
            self._sam_accum if current is None else (*self._sam_accum, current))
        self.update()

    def can_undo_sam_point(self) -> bool:
        return bool(self._sam_undo)

    def can_redo_sam_point(self) -> bool:
        return bool(self._sam_redo)

    def undo_sam_point(self) -> bool:
        """Take back the last unconfirmed click (stepping into the previous
        region if that click started a new one); returns True if one was."""
        if not self._sam_undo:
            return False
        self._sam_redo.append(self._sam_step_state())
        self._sam_restore(self._sam_undo.pop())
        self.history_changed.emit()
        return True

    def redo_sam_point(self) -> bool:
        """Put back the click undo_sam_point took; returns True if one was."""
        if not self._sam_redo:
            return False
        self._sam_undo.append(self._sam_step_state())
        self._sam_restore(self._sam_redo.pop())
        self.history_changed.emit()
        return True

    def commit_sam(self) -> bool:
        """OR the preview into the current class, at the width it was
        selected with; returns True if anything written."""
        cid = self.current_class_id
        if self._sam_preview is None or self._ensure_layer(cid) is None:
            return False
        self._show_for_edit(cid)
        self._begin_mask_edit()
        region = self._sam_preview > 0
        self.layers[cid][region] = 255
        self._clear_other_areas(cid, region)
        self._end_mask_edit()
        self._clear_sam_state()
        self._touch_mask()
        self.mask_edited.emit()
        self.update()
        return True

    def cancel_sam(self) -> None:
        self._clear_sam_state()
        self.update()

    def clear_measurement(self) -> None:
        self._measure_points = []
        self.update()

    def measure_points(self) -> list[tuple[float, float]]:
        """The current manual-measurement points (image coords); copy."""
        return list(self._measure_points)

    def set_measure_points(self, points) -> None:
        """Restore a persisted manual-measurement line (display only). The line
        is drawn whenever points are set, independent of measure mode."""
        self._measure_points = (
            [(float(x), float(y)) for x, y in points] if points else [])
        self.update()

    def set_aruco_corners(self, corners) -> None:
        """Set the ArUco marker corners (4x2) to overlay, or None to clear.
        Display-only; not written to Result/<stem>.png by export_result()."""
        self._aruco_corners = corners
        self.update()

    def set_highlight(self, arr: np.ndarray | None) -> None:
        """Store the 0/1/2 highlight mask + precompute its halo ring (the
        dilated region minus the current mask, so the mask keeps its colour)."""
        from labeling_tool.core.canvas.overlay_painter import compute_highlight_halo
        self.highlight_mask = arr
        self._highlight_halo = compute_highlight_halo(arr, *self.layers.values())
        self._touch_mask()
        self.update()

    def set_repair15(self, arr: np.ndarray | None) -> None:
        """Compute external contours (image coords) of the 0/255 mask, once."""
        if arr is None:
            self.repair15_contours = None
        else:
            self.repair15_contours = outer_contours(arr) or None
        self.update()

    # ------------------------------------------------------------------
    # Qt events
    # ------------------------------------------------------------------
    def resizeEvent(self, event):
        if self._pixmap is not None:
            self.viewport.fit_to(self.width(), self.height())
        super().resizeEvent(event)

    def wheelEvent(self, event):
        if self._pixmap is None:
            return
        angle = event.angleDelta()
        factor = wheel_zoom_factor(angle.x(), angle.y(), 1.15)
        if factor is None:
            return
        if self.viewport.zoom_at(event.x(), event.y(), factor,
                                 self.width(), self.height()):
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(40, 40, 40))

        if self._pixmap:
            from PyQt5.QtCore import QRect
            sw = int(self.viewport.img_w * self.viewport.scale)
            sh = int(self.viewport.img_h * self.viewport.scale)
            dest = QRect(self.viewport.offset.x(), self.viewport.offset.y(), sw, sh)
            painter.drawPixmap(dest, self._pixmap)

        if self._pixmap is not None:
            self._draw_cached_overlay(painter)

        if (self._pixmap is not None and self.show_highlight
                and self._highlight_halo is not None):
            from labeling_tool.core.canvas.overlay_painter import (
                paint_single_color_overlay,
            )
            paint_single_color_overlay(
                painter, self.viewport, self.width(), self.height(),
                self._highlight_halo, (255, 255, 0), alpha=90)

        if (self._pixmap is not None and self.show_repair15
                and self.repair15_contours is not None):
            self._paint_repair15(painter)

        if (self._pixmap is not None and self.sam_mode
                and self._sam_preview is not None):
            from labeling_tool.core.canvas.overlay_painter import (
                paint_selection_overlay,
            )
            # in the colour it will have once confirmed (the crack red)
            paint_selection_overlay(
                painter, self.viewport, self.width(), self.height(),
                self._sam_preview, self.class_registry.rgb(self.current_class_id))
        if self._pixmap is not None and self.sam_mode:
            self._paint_sam_points(painter)

        # bbox overlay (always visible, including when bbox_mode is off)
        if self._pixmap is not None:
            paint_bboxes(
                painter, self.viewport,
                self.bbox_interaction.boxes,
                self.bbox_interaction.selected_idx,
                self.bbox_interaction.in_progress_clicks,
                rot_offset_image_px=self._bbox_rot_offset_image_px(),
            )

        # ArUco overlay (display only; never written to Result/<stem>.png)
        if self._pixmap is not None and self._aruco_corners is not None:
            self._paint_aruco_outline(painter)

        if self._pixmap is not None and self._measure_points:
            self._paint_measurement(painter)

        # no brush circle while a click would fill (the cursor is a cross)
        if (self.brush_mode and self._mouse_pos_widget is not None
                and (not self.fill_mode or self._brush_erase)):
            self._paint_brush_cursor(painter)

    def _draw_cached_overlay(self, painter: QPainter):
        """Composite the mask overlay, rebuilding it only when the masks or the
        viewport actually change. Brush-cursor moves (the common case while
        hovering) reuse the cached pixmap instead of re-resizing the masks."""
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        key = (round(self.viewport.scale, 6),
               self.viewport.offset.x(), self.viewport.offset.y(),
               w, h, self._mask_revision)
        if self._overlay_pixmap is None or key != self._overlay_key:
            pm = QPixmap(w, h)
            pm.fill(Qt.transparent)
            op = QPainter(pm)
            reg = self.class_registry
            ordered = sorted(c for c in self.layers if c != CRACK_ID) + [CRACK_ID]
            paint_layer_overlays(op, self.viewport, w, h,
                                 [(self.layers.get(c), reg.rgb(c)) for c in ordered
                                  if c not in self.hidden_classes])
            op.end()
            self._overlay_pixmap = pm
            self._overlay_key = key
        painter.drawPixmap(0, 0, self._overlay_pixmap)

    def _paint_sam_points(self, painter: QPainter):
        from PyQt5.QtGui import QColor, QPen
        from PyQt5.QtCore import QPointF
        for (ix, iy), lab in zip(self._sam_points, self._sam_labels):
            wx, wy = self.viewport.image_to_widget(ix, iy)
            color = QColor(60, 220, 90) if lab == 1 else QColor(230, 70, 70)
            painter.setPen(QPen(QColor(20, 20, 20), 2))
            painter.setBrush(color)
            painter.drawEllipse(QPointF(wx, wy), 5, 5)

    def _paint_repair15(self, painter: QPainter):
        """Draw the 15cm boundary as cyan outline polylines (line only)."""
        pen = QPen(QColor(0, 200, 255, 230), 2, Qt.SolidLine)
        painter.setPen(pen)
        painter.setBrush(QBrush(Qt.NoBrush))
        for cnt in self.repair15_contours:
            pts = cnt.reshape(-1, 2)
            if len(pts) < 2:
                continue
            wpts = [QPointF(*self.viewport.image_to_widget(float(x), float(y)))
                    for x, y in pts]
            for i in range(len(wpts)):
                painter.drawLine(wpts[i], wpts[(i + 1) % len(wpts)])

    def _paint_aruco_outline(self, painter: QPainter):
        """Draw the detected ArUco marker outline + corner dots."""
        corners = self._aruco_corners
        widget_pts = [
            QPointF(*self.viewport.image_to_widget(float(x), float(y)))
            for x, y in corners
        ]
        pen = QPen(QColor(0, 220, 220, 230), 2, Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(QBrush(Qt.NoBrush))
        for i in range(4):
            painter.drawLine(widget_pts[i], widget_pts[(i + 1) % 4])
        # Corner dots so the user can spot the detected marker easily.
        painter.setBrush(QBrush(QColor(0, 220, 220, 230)))
        painter.setPen(QPen(QColor(20, 20, 20, 255), 1))
        for p in widget_pts:
            painter.drawEllipse(p, 4, 4)
        # Label "ArUco" near TL corner
        tl = widget_pts[0]
        painter.setPen(QPen(QColor(0, 220, 220, 230), 1))
        painter.drawText(QPointF(tl.x() + 6, tl.y() - 6), "ArUco")

    def _paint_measurement(self, painter: QPainter):
        """Draw the manual measurement points and connecting line."""
        pts = [QPointF(*self.viewport.image_to_widget(float(x), float(y)))
               for x, y in self._measure_points]
        pen = QPen(QColor(255, 200, 0, 240), 2, Qt.SolidLine)
        painter.setPen(pen)
        if len(pts) == 2:
            painter.drawLine(pts[0], pts[1])
        painter.setBrush(QBrush(QColor(255, 200, 0, 240)))
        painter.setPen(QPen(QColor(20, 20, 20, 255), 1))
        for p in pts:
            painter.drawEllipse(p, 4, 4)

    def _paint_brush_cursor(self, painter: QPainter):
        wx, wy = self._mouse_pos_widget
        radius_w = self.brush_size * self.viewport.scale
        if self._brush_erase:
            color = QColor(255, 80, 80)
        else:
            color = QColor(*self.class_registry.rgb(self.current_class_id))
        painter.setPen(QPen(color, 2, Qt.DashLine))
        painter.setBrush(QBrush(QColor(0, 0, 0, 0)))
        painter.drawEllipse(QPointF(wx, wy), radius_w, radius_w)

    # ------------------------------------------------------------------
    # Brush helpers
    # ------------------------------------------------------------------
    def _active_brush_mask(self) -> np.ndarray | None:
        return self._ensure_layer(self.current_class_id)

    def _brush_paint_at(self, p1, p2):
        m = self._active_brush_mask()
        if m is None:
            return
        x1, y1 = int(p1[0]), int(p1[1])
        x2, y2 = int(p2[0]), int(p2[1])
        thickness = max(1, int(self.brush_size * 2))
        value = 0 if self._brush_erase else 255
        cv2.line(m, (x1, y1), (x2, y2),
                 value, thickness=thickness, lineType=cv2.LINE_8)
        if not self._brush_erase:
            self._clear_other_areas(
                self.current_class_id,
                lambda layer: cv2.line(layer, (x1, y1), (x2, y2), 0,
                                       thickness=thickness, lineType=cv2.LINE_8))
        self._touch_mask()

    # ------------------------------------------------------------------
    # Fill
    # ------------------------------------------------------------------
    def set_fill_mode(self, enabled: bool) -> None:
        self.fill_mode = bool(enabled)
        if not self._panning:
            self._restore_mode_cursor()
        self.update()

    def fill_at(self, ix: float, iy: float) -> bool:
        """Fill the closed region around image point (ix, iy) with the
        current class; True when something was filled. Area classes only: a
        crack is a line. Every labelled pixel of any class is a border, so
        the fill never writes over a label -- the crack stays on top and
        area classes stay exclusive without clearing anything."""
        cid = self.current_class_id
        if (self.read_only or self._pixmap is None or self._brushing
                or not self.class_registry.is_area(cid)):
            return False
        barrier = fill.labelled(self.layers.values())
        if barrier is None:
            return False
        # The borders decide what is filled: none of them may be hidden.
        for other in [c for c in self.hidden_classes
                      if self.layers.get(c) is not None and self.layers[c].any()]:
            self._show_for_edit(other)
        found = fill.closed_region(barrier, int(ix), int(iy))
        if found is None:
            return False                 # on a label, or beside the photo
        if found is fill.OPEN:
            self.fill_refused.emit("fill_not_closed")
            return False
        x0, y0, region = found
        target = self._ensure_layer(cid)
        h, w = region.shape
        view = target[y0:y0 + h, x0:x0 + w]
        before = view.copy()
        view[region] = 255
        # the changed rectangle is known: no need to compare whole layers
        if self._history.record_patch(cid, y0, x0, before, view):
            self.history_changed.emit()
        self._show_for_edit(cid)
        self._touch_mask()
        self.mask_edited.emit()
        self.update()
        return True

    # ------------------------------------------------------------------
    # Mouse events
    # ------------------------------------------------------------------
    def mousePressEvent(self, event):
        if self._pixmap is None:
            return
        ix, iy = self.viewport.widget_to_image(event.x(), event.y())

        if (self._panning or self._brushing
                or self.bbox_interaction.dragging is not None):
            return      # one drag at a time; a second button changes nothing
        # Drag the view: middle button in every tool, Ctrl+left in every
        # tool, plain left in 보기 (no editing tool owns the left button).
        if (event.button() == Qt.MiddleButton
                or (event.button() == Qt.LeftButton
                    and (event.modifiers() & Qt.ControlModifier
                         or (self._is_view_only() and not self.read_only)))):
            self._panning = True
            self._pan_button = event.button()
            self._pan_start_widget = (event.x(), event.y())
            self._pan_start_offset = QPoint(self.viewport.offset)
            self.setCursor(Qt.ClosedHandCursor)
            return

        if self.read_only:
            return

        inside = self._in_image(ix, iy)
        if self.sam_mode:
            if not inside:
                return      # a click beside the photo is not a SAM point
            if event.button() == Qt.LeftButton:
                self._sam_add_point(ix, iy, 1)     # foreground
            elif event.button() == Qt.RightButton:
                self._sam_add_point(ix, iy, 0)     # background
            return

        if self.measure_mode:
            if event.button() == Qt.LeftButton and inside:
                if len(self._measure_points) >= 2:
                    self._measure_points = []      # start a fresh measurement
                self._measure_points.append((ix, iy))
                if len(self._measure_points) == 2:
                    (x1, y1), (x2, y2) = self._measure_points
                    dist = float(np.hypot(x2 - x1, y2 - y1))
                    self.measure_completed.emit(dist)
                self.update()
            return

        if self.bbox_mode:
            if event.button() == Qt.LeftButton:
                if not inside and self.bbox_interaction.hit_test(
                        ix, iy,
                        hit_tol_image_px=self._bbox_hit_tol_image_px(),
                        rot_offset_image_px=self._bbox_rot_offset_image_px(),
                )[0] == "none":
                    return  # no new point beside the photo; handles still drag
                changed = self.bbox_interaction.on_left_press(
                    ix, iy,
                    hit_tol_image_px=self._bbox_hit_tol_image_px(),
                    rot_offset_image_px=self._bbox_rot_offset_image_px(),
                )
                if changed:
                    self.bbox_edited.emit()
                    self.update()
            return

        if self.brush_mode:
            if self.fill_mode and event.button() == Qt.LeftButton:
                if inside:
                    self.fill_at(ix, iy)
                return
            self._brush_button = event.button()
            if event.button() == Qt.LeftButton:
                self._brushing = True
                self._brush_erase = False
            elif event.button() == Qt.RightButton:
                self._brushing = True
                self._brush_erase = True
            else:
                return
            # the layer must exist before the snapshot so undo can restore it
            self._ensure_layer(self.current_class_id)
            self._show_for_edit(self.current_class_id)
            self._begin_mask_edit()
            self._brush_paint_at((ix, iy), (ix, iy))
            self._brush_last_pt = (int(ix), int(iy))
            self.mask_edited.emit()
            self.update()

    def _is_view_only(self) -> bool:
        """보기: no editing tool and no measuring is active."""
        return not (self.brush_mode or self.sam_mode or self.bbox_mode
                    or self.measure_mode)

    def _restore_mode_cursor(self) -> None:
        if self.read_only:
            self.setCursor(Qt.ForbiddenCursor)
        elif self.measure_mode or self.fill_mode:
            self.setCursor(Qt.CrossCursor)
        else:
            self.unsetCursor()

    def _in_image(self, ix: float, iy: float) -> bool:
        return (0 <= ix < self.viewport.img_w) and (0 <= iy < self.viewport.img_h)

    def mouseMoveEvent(self, event):
        ix, iy = self.viewport.widget_to_image(event.x(), event.y())

        if self._panning:
            dx = event.x() - self._pan_start_widget[0]
            dy = event.y() - self._pan_start_widget[1]
            self.viewport.pan_to(self._pan_start_offset, dx, dy)
            self.update()
            return
        if self.read_only:
            return

        if self.bbox_mode:
            if self.bbox_interaction.dragging is not None:
                if self.bbox_interaction.on_mouse_drag(ix, iy):
                    self.bbox_edited.emit()
                    self.update()
            else:
                # Hover feedback: pick a cursor that hints what the click
                # would do at the current position.
                kind, detail = self.bbox_interaction.hit_test(
                    ix, iy,
                    hit_tol_image_px=self._bbox_hit_tol_image_px(),
                    rot_offset_image_px=self._bbox_rot_offset_image_px(),
                )
                if kind == "handle":
                    self.setCursor(
                        self._CURSOR_BY_HANDLE.get(detail, Qt.ArrowCursor))
                elif kind == "body":
                    self.setCursor(Qt.SizeAllCursor)
                else:
                    self.setCursor(Qt.ArrowCursor)
            return

        if self.brush_mode:
            self._mouse_pos_widget = (event.x(), event.y())
            if self._brushing:
                cur = (int(ix), int(iy))
                last = self._brush_last_pt or cur
                self._brush_paint_at(last, cur)
                self._brush_last_pt = cur
                self.mask_edited.emit()
            self.update()

    def mouseReleaseEvent(self, event):
        if self._panning:
            if event.button() == self._pan_button:
                self._panning = False
                self._restore_mode_cursor()
            return

        if self.bbox_mode and event.button() == Qt.LeftButton:
            if self.bbox_interaction.on_release():
                self.update()
            return

        if (self.brush_mode and self._brushing
                and event.button() == self._brush_button):
            self.finish_brush_stroke()

    def finish_brush_stroke(self) -> None:
        """End the stroke in progress (mouse release, or the brush turned off
        while the button is still held); no-op when none is open."""
        if not self._brushing:
            return
        self._brushing = False
        self._brush_erase = False       # the cursor circle is the brush's again
        self._brush_last_pt = None
        self._end_mask_edit()
        self.update()

    def leaveEvent(self, event):
        self._mouse_pos_widget = None
        self.update()
        super().leaveEvent(event)
