"""Button and label icons for the dark theme.

The SVGs in labeling_tool/resources/icons are Lucide line icons drawn in
`currentColor`; Qt's SVG renderer has no notion of that, so each file is
recolored here before rasterizing. They live in the app layer, so adding or
changing an icon reaches installed users through the update zip.
"""

from __future__ import annotations

import re
from functools import lru_cache

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QIcon, QPainter, QPixmap

from labeling_tool.core.app_paths import resource_path

# Matches QPushButton's text color in core/window/styles.py.
THEME_COLOR = "#e0e0e0"
PRIMARY_COLOR = "#ffffff"
DISABLED_COLOR = "#5a5f66"
ICON_SIZE = QSize(16, 16)
# Clear space kept to the right of an icon that sits beside a button's text.
# Qt itself leaves only 4 px there, which reads as glued on; with this the
# distance is about one space of the UI font. Part of the picture rather than
# a space in the label, so the translations stay clean and every button gets
# the same distance.
TEXT_ICON_GAP = 4
TEXT_ICON_SIZE = QSize(ICON_SIZE.width() + TEXT_ICON_GAP, ICON_SIZE.height())


def _svg(name: str, color: str, px: int) -> bytes:
    """The SVG recolored and sized to px: the files say 24x24, and drawing
    at 24 then shrinking to 16 left jagged edges. The viewBox stays 24, so
    the drawing scales exactly. Empty when the file is missing."""
    try:
        text = resource_path(f"icons/{name}.svg").read_text(encoding="utf-8")
    except OSError:
        return b""
    text = re.sub(r'\b(width|height)="24"', lambda m: f'{m.group(1)}="{px}"', text)
    return text.replace("currentColor", color).encode("utf-8")


def _render(name: str, color: str, px: int) -> QPixmap:
    """Null when the file is missing or the SVG plugin is absent: a blank
    icon, never a crash (the selftest catches the plugin case)."""
    pm = QPixmap()
    data = _svg(name, color, px)
    if data:
        pm.loadFromData(data, "SVG")
    return pm


@lru_cache(maxsize=None)
def icon(name: str, primary: bool = False) -> QIcon:
    """`name` is a file in resources/icons without .svg. Primary icons are
    white, for the blue primaryAction buttons."""
    result = QIcon()
    color = PRIMARY_COLOR if primary else THEME_COLOR
    for px in (16, 18, 24, 32, 48):
        result.addPixmap(_render(name, color, px), QIcon.Normal)
        result.addPixmap(_render(name, DISABLED_COLOR, px), QIcon.Disabled)
    return result


def pixmap(name: str, px: int = 16) -> QPixmap:
    """For QLabel decorations (section titles, status lines)."""
    return icon(name).pixmap(px, px)


def _with_gap(drawing: QPixmap, scale: int) -> QPixmap:
    """`drawing` on a canvas TEXT_ICON_GAP (times scale) wider, the extra
    columns transparent. Null stays null (see _render)."""
    if drawing.isNull():
        return drawing
    canvas = QPixmap(drawing.width() + TEXT_ICON_GAP * scale, drawing.height())
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.drawPixmap(0, 0, drawing)
    painter.end()
    return canvas


@lru_cache(maxsize=None)
def text_icon(name: str, primary: bool = False) -> QIcon:
    """The icon for a button that also has text: the same drawing as icon(),
    with TEXT_ICON_GAP of clear space on its right. It only shows at
    TEXT_ICON_SIZE, so use set_text_icon(). Buttons without text keep icon(),
    which stays centred."""
    result = QIcon()
    color = PRIMARY_COLOR if primary else THEME_COLOR
    # 1x, and 2x / 3x for high-density screens (Qt picks by size)
    for scale in (1, 2, 3):
        px = ICON_SIZE.width() * scale
        for mode, shade in ((QIcon.Normal, color), (QIcon.Disabled, DISABLED_COLOR)):
            spaced = _with_gap(_render(name, shade, px), scale)
            if not spaced.isNull():
                result.addPixmap(spaced, mode)
    return result


def set_text_icon(button, name: str, primary: bool = False) -> None:
    """Give a button with text its icon, at the size that shows the gap.
    Every text button in the app goes through here so they all look alike."""
    button.setIcon(text_icon(name, primary))
    button.setIconSize(TEXT_ICON_SIZE)
