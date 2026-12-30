"""Button icons: Lucide SVGs in labeling_tool/resources/icons, recolored to
the dark theme at load, shipped in the app layer (no runtime change)."""
import re
from pathlib import Path

from PyQt5.QtWidgets import QApplication

from labeling_tool.ui import icons

_app = QApplication.instance() or QApplication([])
REPO = Path(__file__).resolve().parents[2]
ICON_DIR = REPO / "labeling_tool" / "resources" / "icons"


def _used_names():
    names = set()
    for path in (REPO / "labeling_tool").rglob("*.py"):
        if "tests" in path.parts:
            continue
        names |= set(re.findall(
            r"""icons\.(?:icon|pixmap|text_icon|set_text_icon)\(\s*(?:[\w.]+\s*,\s*)?["']([\w-]+)["']""",
            path.read_text(encoding="utf-8")))
    return names


def test_every_icon_the_code_asks_for_exists():
    used = _used_names()
    assert used, "no icon is used anywhere"
    missing = sorted(n for n in used if not (ICON_DIR / f"{n}.svg").is_file())
    assert not missing, missing


def _solid_colors(ic):
    img = ic.pixmap(24, 24).toImage()
    return [img.pixelColor(x, y) for x in range(24) for y in range(24) if img.pixelColor(x, y).alpha() > 200]


def _near(color, hex_):
    from PyQt5.QtGui import QColor
    ref = QColor(hex_)
    return all(abs(a - b) <= 2 for a, b in ((color.red(), ref.red()), (color.green(), ref.green()), (color.blue(), ref.blue())))


def test_an_icon_renders_in_the_theme_color():
    ic = icons.icon("download")
    assert not ic.isNull()
    colors = _solid_colors(ic)
    assert colors and all(_near(c, icons.THEME_COLOR) for c in colors)


def test_a_primary_icon_is_white():
    colors = _solid_colors(icons.icon("download", primary=True))
    assert colors and all(_near(c, "#ffffff") for c in colors)


def test_the_build_ships_the_icons_and_their_license():
    spec = (REPO / "packaging" / "labeling_tool.spec").read_text(encoding="utf-8")
    assert '"icons"' in spec and "*.svg" in spec
    assert (ICON_DIR / "LICENSE-lucide.txt").is_file()


def test_each_size_is_drawn_at_that_size_not_rescaled():
    """Lucide SVGs say width/height 24; drawing them at 24 and shrinking to
    16 with nearest-neighbour gave jagged edges. Each size renders natively."""
    for px in (16, 18, 24, 32):
        assert f'width="{px}"' in icons._svg("download", icons.THEME_COLOR, px).decode()
        assert icons._render("download", icons.THEME_COLOR, px).width() == px


def test_a_missing_icon_file_is_a_blank_icon_not_a_crash():
    ic = icons.icon("no-such-icon")      # a broken bundle must not crash a dialog
    pm = ic.pixmap(16, 16)
    assert pm.isNull() or pm.toImage().pixelColor(8, 8).alpha() == 0


def test_the_selftest_checks_that_svg_icons_render():
    from labeling_tool import selftest
    names = [name for name, _ in selftest._checks("full")]
    assert "SVG icons render" in names
    dict(selftest._checks("full"))["SVG icons render"]()        # passes here


# --- icons beside a button's text ---------------------------------------------

def _alpha_columns(pm):
    img = pm.toImage()
    return [max(img.pixelColor(x, y).alpha() for y in range(img.height()))
            for x in range(img.width())]


def test_a_text_icon_keeps_clear_space_on_its_right():
    """Qt puts a button's text 4 px after its icon, which reads as glued on.
    The gap is part of the icon, so no label needs a leading space."""
    size = icons.TEXT_ICON_SIZE
    assert (size.width(), size.height()) == (16 + icons.TEXT_ICON_GAP, 16)
    assert icons.TEXT_ICON_GAP >= 3
    pm = icons.text_icon("download").pixmap(size)
    assert (pm.width(), pm.height()) == (size.width(), size.height())
    columns = _alpha_columns(pm)
    assert max(columns[:16]) > 200                    # the drawing
    assert max(columns[16:]) == 0                     # the gap


def test_a_text_icon_draws_the_same_picture_as_the_plain_icon():
    plain = icons.icon("download").pixmap(16, 16).toImage()
    spaced = icons.text_icon("download").pixmap(icons.TEXT_ICON_SIZE).toImage()
    assert all(plain.pixelColor(x, y) == spaced.pixelColor(x, y)
               for x in range(16) for y in range(16))


def test_a_text_icon_is_sharp_on_a_high_density_screen():
    """A 2x screen asks for twice the pixels: drawn at that size, not scaled up."""
    from PyQt5.QtCore import QSize
    size = icons.TEXT_ICON_SIZE
    ic = icons.text_icon("download")
    assert QSize(size.width() * 2, size.height() * 2) in ic.availableSizes()


def test_a_primary_text_icon_is_white_and_a_disabled_one_is_dim():
    from PyQt5.QtGui import QIcon
    ic = icons.text_icon("download", primary=True)
    img = ic.pixmap(icons.TEXT_ICON_SIZE).toImage()
    solid = [img.pixelColor(x, y) for x in range(16) for y in range(16)
             if img.pixelColor(x, y).alpha() > 200]
    assert solid and all(_near(c, "#ffffff") for c in solid)
    img = ic.pixmap(icons.TEXT_ICON_SIZE, QIcon.Disabled).toImage()
    solid = [img.pixelColor(x, y) for x in range(16) for y in range(16)
             if img.pixelColor(x, y).alpha() > 200]
    assert solid and all(_near(c, icons.DISABLED_COLOR) for c in solid)


def test_set_text_icon_sets_the_icon_and_the_size_that_shows_the_gap():
    from PyQt5.QtWidgets import QPushButton
    btn = QPushButton("text")
    icons.set_text_icon(btn, "download", primary=True)
    assert not btn.icon().isNull()
    assert btn.iconSize() == icons.TEXT_ICON_SIZE
    shown = btn.icon().pixmap(btn.iconSize()).toImage()
    assert shown == icons.text_icon("download", primary=True).pixmap(icons.TEXT_ICON_SIZE).toImage()


def test_an_icon_only_button_stays_centred():
    """icon() has no gap: a button without text keeps its picture in the middle."""
    columns = _alpha_columns(icons.icon("download").pixmap(16, 16))
    first = next(i for i, a in enumerate(columns) if a)
    last = next(i for i, a in reversed(list(enumerate(columns))) if a)
    assert abs(first - (15 - last)) <= 1


def test_a_missing_text_icon_is_blank_not_a_crash():
    pm = icons.text_icon("no-such-icon").pixmap(icons.TEXT_ICON_SIZE)
    assert pm.isNull() or max(_alpha_columns(pm)) == 0


def test_the_open_button_icon_exists():
    assert (ICON_DIR / "external-link.svg").is_file()
    assert not icons.icon("external-link").pixmap(16, 16).isNull()
