"""Ask for a new damage class: its name in Korean, English and Chinese,
and a colour (pre-picked).

Korean comes first and is the only required name: it is the official one,
and it is shown wherever a name in another language is missing. Nothing is
pre-filled by translation; a wrong name would spread to every PC.
"""

from __future__ import annotations

from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QColorDialog, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QPushButton,
)

from labeling_tool.core.classes import MAX_NAME_LEN, NAME_LANGS, PRIMARY_LANG
from labeling_tool.core.i18n import language_manager

_MIN_WIDTH = 380
# Room a line edit needs around its text (frame and inner margins).
_EDIT_PADDING = 28


class AddClassDialog(QDialog):
    def __init__(self, color: str, tr, parent=None):
        super().__init__(parent)
        self._tr = tr
        self._color = color
        self.setMinimumWidth(_MIN_WIDTH)
        form = QFormLayout(self)
        self.name_edits: dict[str, QLineEdit] = {}
        self._labels: dict[str, QLabel] = {}
        for lang in NAME_LANGS:                 # Korean first
            edit = QLineEdit()
            edit.setMaxLength(MAX_NAME_LEN)
            self.name_edits[lang] = edit
            self._labels[lang] = QLabel()
            form.addRow(self._labels[lang], edit)
        self.color_button = QPushButton()
        self.color_button.clicked.connect(self._pick_color)
        self._show_color()
        self._labels["color"] = QLabel()
        form.addRow(self._labels["color"], self.color_button)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.name_edits[PRIMARY_LANG].textChanged.connect(self._update_ok)
        self._retranslate()
        self._update_ok()
        self.name_edits[PRIMARY_LANG].setFocus()
        # The language can change while this is open (another window's
        # language box); the main window disconnects the same way. A method
        # and not a lambda: PyQt no longer calls a method of a destroyed
        # dialog, while a lambda would run and touch it.
        self._lang_conn = language_manager().languageChanged.connect(
            self._on_language_changed_elsewhere)

    def names(self) -> dict:
        """{"ko", "en", "zh"}: trimmed, "" where nothing was entered."""
        return {lang: edit.text().strip() for lang, edit in self.name_edits.items()}

    def color(self) -> str:
        return self._color

    def done(self, result: int) -> None:
        if self._lang_conn is not None:
            language_manager().languageChanged.disconnect(self._lang_conn)
            self._lang_conn = None
        super().done(result)

    def _on_language_changed_elsewhere(self, _code: str) -> None:
        self._retranslate()

    def _retranslate(self) -> None:
        tr = self._tr
        self.setWindowTitle(tr("class_add_title"))
        for lang, edit in self.name_edits.items():
            self._labels[lang].setText(tr(f"class_add_name_{lang}"))
            # Why Korean is asked for, and what an empty field means, is
            # said in the field itself and its tooltip: no extra text.
            kind = "ko" if lang == PRIMARY_LANG else "other"
            edit.setPlaceholderText(tr(f"class_add_{kind}_hint"))
            edit.setToolTip(tr(f"class_add_{kind}_tip"))
            self._labels[lang].setToolTip(edit.toolTip())
        # The placeholders carry what the user has to know, so they must
        # never be cut off: fonts differ between Windows, macOS and Linux,
        # and the fields are made as wide as the longest one needs.
        need = max(edit.fontMetrics().horizontalAdvance(edit.placeholderText())
                   for edit in self.name_edits.values()) + _EDIT_PADDING
        for edit in self.name_edits.values():
            edit.setMinimumWidth(need)
        self._labels["color"].setText(tr("class_add_color"))
        # No app-wide Qt translator: name the standard buttons ourselves.
        self.buttons.button(QDialogButtonBox.Ok).setText(tr("class_add_ok"))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr("class_add_cancel"))

    def _update_ok(self) -> None:
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(
            bool(self.names()[PRIMARY_LANG]))

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._color), self)
        if chosen.isValid():
            self._color = chosen.name().upper()
            self._show_color()

    def _show_color(self) -> None:
        self.color_button.setText(self._color)
        self.color_button.setStyleSheet(
            f"background-color: {self._color}; color: #101010;")
