"""The list column's collapse / expand icons are filled carets from
Phosphor (MIT), the fill tool's is Lucide's paint bucket; each source's
licence text ships next to the icons."""
from pathlib import Path

from PyQt5.QtWidgets import QApplication

from labeling_tool.ui import icons

_app = QApplication.instance() or QApplication([])
REPO = Path(__file__).resolve().parents[2]
ICON_DIR = REPO / "labeling_tool" / "resources" / "icons"


def _ink(name):
    img = icons.icon(name).pixmap(24, 24).toImage()
    return [(x, y) for x in range(24) for y in range(24)
            if img.pixelColor(x, y).alpha() > 200]


def test_the_carets_are_filled_and_point_left_and_right():
    left, right = _ink("caret-left-fill"), _ink("caret-right-fill")
    assert len(left) > 60 and len(right) > 60          # a solid shape, not a line

    def tip_side(points):
        # the column with the fewest inked pixels is the tip of the triangle
        xs = [x for x, _y in points]
        count = {x: xs.count(x) for x in set(xs)}
        return "left" if count[min(xs)] < count[max(xs)] else "right"
    assert tip_side(left) == "left" and tip_side(right) == "right"


def test_the_paint_bucket_renders():
    assert _ink("paint-bucket")


def test_every_icon_source_ships_its_licence():
    assert "MIT License" in (ICON_DIR / "LICENSE-phosphor.txt").read_text(encoding="utf-8")
    assert "LICENSE-phosphor.txt" in (ICON_DIR / "LICENSE-lucide.txt").read_text(encoding="utf-8")
    spec = (REPO / "packaging" / "labeling_tool.spec").read_text(encoding="utf-8")
    assert '"LICENSE-*.txt"' in spec
