"""Visibility switches of the damage classes: one checkbox per class (colour
swatch, name) in two columns. They only decide what the canvas draws; the
masks, saving and uploading never look at them."""

from __future__ import annotations

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPixmap
from PyQt5.QtWidgets import QCheckBox, QGridLayout, QScrollArea, QWidget

COLUMNS = 2
# Rows shown without scrolling. A server can hold up to 252 classes; past
# this the switches scroll inside their own box, so the tool panel itself
# never grows a scroll bar.
MAX_ROWS = 3
# Width given to a name before it is cut with "…": two columns must fit the
# panel's 340 px minimum with the box's own scroll bar showing.
NAME_WIDTH = 88
_SPACING = 4


def _swatch(rgb: tuple[int, int, int]) -> QIcon:
    pm = QPixmap(12, 12)
    pm.fill(QColor(*rgb))
    return QIcon(pm)


class ClassToggles(QScrollArea):
    """toggled(class id, shown) fires only for a user click; set_classes
    and set_checked never emit."""

    toggled = pyqtSignal(int, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("classToggles")
        self.setFrameShape(QScrollArea.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)             # keys stay with the canvas
        self._inner = QWidget()
        self._inner.setObjectName("classTogglesInner")
        self._grid = QGridLayout(self._inner)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(6)
        self._grid.setVerticalSpacing(_SPACING)
        for column in range(COLUMNS):
            self._grid.setColumnStretch(column, 1)
        self.setWidget(self._inner)
        self._boxes: dict[int, QCheckBox] = {}
        self._fit_height()

    def class_ids(self) -> list[int]:
        return list(self._boxes)

    def boxes(self) -> list[QCheckBox]:
        return list(self._boxes.values())

    def box(self, cid: int) -> QCheckBox:
        return self._boxes[int(cid)]

    def set_classes(self, entries, hidden=frozenset(), tip=None) -> None:
        """entries: (class id, shown name, rgb) in list order; ids in
        `hidden` start unchecked. `tip(name)` gives each box its tooltip."""
        for box in self._boxes.values():
            self._grid.removeWidget(box)
            box.setParent(None)
            box.deleteLater()
        self._boxes = {}
        for i, (cid, name, rgb) in enumerate(entries):
            box = QCheckBox()
            box.setIcon(_swatch(rgb))
            box.setIconSize(QSize(12, 12))
            box.setFocusPolicy(Qt.NoFocus)
            # A long user-given name must not widen the panel: cut it here
            # and keep the whole name for the tooltip (and the tests).
            box.setText(box.fontMetrics().elidedText(name, Qt.ElideRight, NAME_WIDTH))
            box.setProperty("class_name", name)
            box.setToolTip(tip(name) if tip is not None else name)
            box.setChecked(int(cid) not in hidden)
            box.toggled.connect(lambda on, cid=int(cid): self.toggled.emit(cid, on))
            self._grid.addWidget(box, i // COLUMNS, i % COLUMNS)
            self._boxes[int(cid)] = box
        self._fit_height()

    def set_checked(self, cid: int, on: bool) -> None:
        box = self._boxes.get(int(cid))
        if box is not None and box.isChecked() != on:
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)

    def _fit_height(self) -> None:
        """As tall as its rows, up to MAX_ROWS; more rows scroll."""
        rows = -(-len(self._boxes) // COLUMNS)
        row_height = (next(iter(self._boxes.values())).sizeHint().height()
                      if self._boxes else 0)
        shown = min(rows, MAX_ROWS)
        self.setFixedHeight(shown * row_height + max(shown - 1, 0) * _SPACING)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarAlwaysOn if rows > MAX_ROWS else Qt.ScrollBarAlwaysOff)
