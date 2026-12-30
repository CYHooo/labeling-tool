"""Dark theme stylesheet for the main window."""

import sys

STYLESHEET_TEMPLATE = """
        QMainWindow, QDialog, QWidget#sidePanel, QWidget#listColumn {
            background-color: #1f2329;
            color: #e0e0e0;
        }
        QLabel { color: #e0e0e0; }
        QLabel#hintText {
            color: #c8ccd4;
            font-size: 14px;
            background-color: #181b20;
            border: 1px solid #2c313a;
            border-radius: 4px;
            padding: 6px 8px;
        }
        QGroupBox {
            border: 1px solid #2c313a;
            border-radius: 6px;
            margin-top: 10px;
            padding-top: 6px;
            font-weight: 600;
            color: #d0d4dc;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            subcontrol-position: top left;
            left: 10px;
            padding: 0 4px;
            background-color: #1f2329;
        }
        QPushButton {
            background-color: #2d333d;
            color: #e0e0e0;
            border: 1px solid #3a4048;
            border-radius: 4px;
            padding: 6px 10px;
            min-height: 24px;
        }
        QPushButton:hover  { background-color: #3a4048; }
        QPushButton:pressed{ background-color: #252a32; }
        QPushButton:disabled {
            color: #5a5f66;
            background-color: #232830;
        }
        QPushButton#primaryAction {
            background-color: #2d6cdf;
            border: 1px solid #2d6cdf;
            color: #ffffff;
            font-weight: 600;
        }
        QPushButton#primaryAction:hover { background-color: #3b7be8; }
        QPushButton#primaryAction:pressed { background-color: #2257bd; }
        QComboBox, QSpinBox, QLineEdit {
            background-color: #2d333d;
            color: #e0e0e0;
            border: 1px solid #3a4048;
            border-radius: 4px;
            padding: 3px 6px;
            min-height: 22px;
        }
        QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled {
            color: #5a5f66;
            background-color: #232830;
            border-color: #2c313a;
        }
        QCheckBox { color: #e0e0e0; spacing: 6px; padding: 2px 0; }
        QRadioButton { color: #e0e0e0; spacing: 6px; padding: 2px 0; }
        QRadioButton:disabled, QCheckBox:disabled { color: #5a5f66; }
        QRadioButton::indicator {
            width: 14px; height: 14px;
            border: 1px solid #5a6270;
            border-radius: 8px;
            background-color: #2d333d;
        }
        QRadioButton::indicator:hover { border-color: #8a929e; }
        QRadioButton::indicator:checked {
            border: 1px solid #2d6cdf;
            background-color: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
                stop:0 #ffffff, stop:0.38 #ffffff, stop:0.45 #2d6cdf, stop:1 #2d6cdf);
        }
        QCheckBox::indicator {
            width: 16px; height: 16px;
            border: 1px solid #3a4048;
            border-radius: 3px;
            background-color: #2d333d;
        }
        QCheckBox::indicator:hover { border-color: #5a6270; }
        QCheckBox::indicator:checked {
            background-color: #2d6cdf;
            border-color: #2d6cdf;
            image: none;
        }
        QCheckBox::indicator:checked:hover { background-color: #3b7be8; }
        QComboBox QAbstractItemView {
            background-color: #2d333d;
            color: #e0e0e0;
            selection-background-color: #2d6cdf;
            border: 1px solid #3a4048;
        }
        QListWidget {
            background-color: #181b20;
            color: #d0d4dc;
            border: 1px solid #2c313a;
            border-radius: 4px;
            padding: 2px;
        }
        QListWidget::item { padding: 4px 6px; }
        QListWidget::item:selected {
            background-color: #2d6cdf;
            color: #ffffff;
        }
        QSlider::groove:horizontal {
            height: 4px;
            background: #2c313a;
            border-radius: 2px;
        }
        QSlider::handle:horizontal {
            background: #2d6cdf;
            width: 14px;
            margin: -5px 0;
            border-radius: 7px;
        }
        QSlider::handle:horizontal:hover { background: #3b7be8; }
        QStatusBar {
            background-color: #181b20;
            color: #9ea3aa;
            border-top: 1px solid #2c313a;
        }
        QProgressBar#uploadProgress {
            background-color: #181b20;
            border: 1px solid #2c313a;
            border-radius: 4px;
            text-align: center;
            color: #e0e0e0;
            min-height: 18px;
        }
        QProgressBar#uploadProgress::chunk {
            background-color: #2d6cdf;
            border-radius: 3px;
        }
        QScrollBar:vertical {
            background: #1f2329;
            width: 10px;
        }
        QScrollBar::handle:vertical {
            background: #3a4048;
            border-radius: 4px;
            min-height: 30px;
        }
        QScrollBar::handle:vertical:hover { background: #4a5160; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QSplitter::handle { background-color: #2c313a; width: 2px; }
        QPushButton#measureToggle:checked {
            background-color: #b8862b;
            border-color: #b8862b;
            color: #ffffff;
            font-weight: 600;
        }
        QPushButton#measureToggle:checked:hover { background-color: #cc972f; }
        QPushButton#toolButton { text-align: left; padding: 6px 10px; }
        QPushButton#toolButton:checked {
            background-color: #2d6cdf;
            border-color: #2d6cdf;
            color: #ffffff;
        }
        QPushButton#toolButton:checked:hover { background-color: #3b7be8; }
        QLabel#helpFootnote { color: #9ea3aa; }
        /* the fill switch of the brush page: on = blue, like a chosen tool
           (not bold: bold text overflows Qt's size hint) */
        QPushButton#fillToggle:checked {
            background-color: #2d6cdf;
            border-color: #2d6cdf;
            color: #ffffff;
        }
        QPushButton#fillToggle:checked:hover { background-color: #3b7be8; }
        QScrollArea#classToggles, QWidget#classTogglesInner { background: transparent; }
        QToolButton#addClassButton {
            background-color: #2d333d;
            border: 1px solid #3a4048;
            border-radius: 4px;
            padding: 2px;
        }
        QToolButton#addClassButton:hover { background-color: #3a4048; }
        QToolButton#addClassButton:disabled { background-color: #232830; }
        QPushButton#compactButton { padding: 2px 10px; min-height: 18px; }
        /* narrow enough for the list column's minimum width in English,
           with fonts wider than usual */
        QPushButton#navIconButton { padding: 6px 4px; }
        QWidget#navRow QPushButton#primaryAction { padding: 6px 8px; }
        QWidget#navRow QPushButton#primaryAction:disabled {
            background-color: #23272e; color: #6b7078; border-color: #2d333d;
        }
        QFrame#listStrip { background-color: #1f2329; border: none; }
        QFrame#listStrip:hover { background-color: #2c313a; }
        QLabel#jobNameLine { font-weight: 600; }
        QLabel#jobCountLine { color: #9ea3aa; }
        /* the collapse / expand carets at the middle of the list's edge */
        QToolButton#listCollapse, QToolButton#listExpand {
            border: none; border-radius: 3px; padding: 0;
            background-color: #2c313a;
        }
        QToolButton#listCollapse:hover, QToolButton#listExpand:hover {
            background-color: #3a4048;
        }
        /* 촬영면 row: narrow buttons so the row fits the narrowest panel; a value
           changed here is amber, like the hand-measured scale */
        QPushButton#surfaceButton { padding: 2px 4px; min-height: 20px; }
        QPushButton#surfaceButton:checked {
            background-color: #2d6cdf;
            border-color: #2d6cdf;
            color: #ffffff;
        }
        QPushButton#surfaceButton[edited="true"]:checked {
            background-color: #b07a20;
            border-color: #b07a20;
        }
        QLabel#surfaceLabel { font-size: 11px; }
        QLabel#surfaceUnknown, QLabel#tiltLabel { color: #9ea3aa; font-size: 11px; }
        QLabel#scaleLabel {
            color: #66d9e8;
            font-size: 13px;
            font-weight: 600;
            font-family: monospace;
            padding: 6px 8px;
            background-color: #181b20;
            border: 1px solid #2c4e58;
            border-radius: 4px;
        }
        QLabel#scaleLabel[manual="true"] {
            color: #f0b54a;
            border-color: #6b5320;
        }
        /* login screen tool tabs: without these the pane falls back to the
           light native palette and the light label text becomes unreadable */
        QTabWidget::pane {
            background-color: #1f2329;
            border: 1px solid #3a4048;
            border-radius: 4px;
            top: -1px;
        }
        QTabWidget > QWidget, QTabWidget QStackedWidget > QWidget {
            background-color: #1f2329;
        }
        QTabBar::tab {
            background-color: #181b20;
            color: #9ea3aa;
            border: 1px solid #3a4048;
            border-bottom: none;
            border-top-left-radius: 4px;
            border-top-right-radius: 4px;
            padding: 6px 14px;
            margin-right: 2px;
        }
        QTabBar::tab:selected {
            background-color: #1f2329;
            color: #f0f0f0;
            border-bottom: 2px solid #2d6cdf;
        }
        QTabBar::tab:hover:!selected { background-color: #2d333d; color: #e0e0e0; }
        /* login screen job list (로컬 작업), matching the QListWidget palette */
        QTableWidget {
            background-color: #181b20;
            alternate-background-color: #1c2026;
            color: #d0d4dc;
            gridline-color: #2c313a;
            border: 1px solid #2c313a;
            border-radius: 4px;
        }
        QTableWidget::item { padding: 3px 6px; }
        QTableWidget::item:selected { background-color: #2d6cdf; color: #ffffff; }
        QHeaderView::section {
            background-color: #232830;
            color: #9ea3aa;
            border: none;
            border-right: 1px solid #2c313a;
            border-bottom: 1px solid #3a4048;
            padding: 4px 6px;
        }
        QTableCornerButton::section { background-color: #232830; border: none; }
        """


def platform_fonts(sheet: str, macos: bool) -> str:
    """The sheet with font families this platform has. macOS knows no
    "monospace" family and would fall back to a proportional font, which
    makes the scale value change width with its digits; Menlo ships with
    every Mac."""
    if not macos:
        return sheet
    return sheet.replace("font-family: monospace;", "font-family: Menlo, monospace;")


STYLESHEET = platform_fonts(STYLESHEET_TEMPLATE, macos=sys.platform == "darwin")
