"""Qt's own texts (OK / Cancel / Yes / No, the colour dialog) in the UI language.

tr() covers the tool's strings; the standard buttons come from Qt, which shows
English unless a QTranslator is installed. The .qm files ship with PyQt5 and
PyInstaller already collects them.
"""

from __future__ import annotations

from PyQt5.QtCore import QCoreApplication, QLibraryInfo, QTranslator

from labeling_tool.core import i18n
from labeling_tool.core.app_paths import resource_path
from labeling_tool.logging_setup import alog

# Qt's file per UI language; English is what Qt shows without one
_QM = {"ko": "qtbase_ko", "zh": "qtbase_zh_CN"}

_translator: QTranslator | None = None      # Qt keeps no reference of its own
_slot = None


def apply() -> None:
    """Replace the installed Qt translation by the current language's."""
    global _translator
    if _translator is not None:
        QCoreApplication.removeTranslator(_translator)
        _translator = None
    name = _QM.get(i18n.current_language())
    if name is None:
        return
    translator = QTranslator()
    folder = QLibraryInfo.location(QLibraryInfo.TranslationsPath)
    # Qt 5.15.2, the last PyQt5 build for Windows, has no Simplified Chinese
    if not (translator.load(name, folder)
            or translator.load(name, str(resource_path("qt")))):
        alog().warning("Qt texts stay English: no %s in %s", name, folder)
        return
    QCoreApplication.installTranslator(translator)
    _translator = translator


def install() -> None:
    """Apply now and again on every language change."""
    global _slot
    uninstall()
    _slot = lambda _code: apply()        # noqa: E731 - kept for disconnect
    i18n.language_manager().languageChanged.connect(_slot)
    apply()


def uninstall() -> None:
    global _slot, _translator
    if _slot is not None:
        i18n.language_manager().languageChanged.disconnect(_slot)
        _slot = None
    if _translator is not None:
        QCoreApplication.removeTranslator(_translator)
        _translator = None
