"""Qt's own texts (OK / Cancel / Yes / No, the colour dialog) follow the
UI language."""
import pytest
from PyQt5.QtWidgets import QApplication, QDialogButtonBox, QInputDialog, QMessageBox

from labeling_tool.core import i18n
from labeling_tool.core.i18n import qt_text

_app = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _installed():
    qt_text.install()
    yield
    qt_text.uninstall()


def _button(which):
    box = QMessageBox()
    box.setStandardButtons(which)
    return box.button(which).text()


@pytest.mark.parametrize("code, ok, cancel, yes", [
    ("ko", "확인", "취소", "예"), ("zh", "确定", "取消", "是"),
    ("en", "OK", "Cancel", "Yes")])
def test_standard_buttons_follow_the_language(code, ok, cancel, yes):
    i18n.set_language(code)
    qt_text.apply()                 # set_language is a no-op when unchanged
    assert _button(QMessageBox.Ok) == ok
    assert _button(QMessageBox.Cancel) == cancel
    assert yes in _button(QMessageBox.Yes)


def test_chinese_works_where_qt_ships_no_file_for_it(monkeypatch, tmp_path):
    """PyQt5's Windows wheels (Qt 5.15.2) have no qtbase_zh_CN.qm."""
    monkeypatch.setattr(qt_text.QLibraryInfo, "location", lambda _which: str(tmp_path))
    i18n.set_language("zh")
    qt_text.apply()
    assert _button(QMessageBox.Cancel) == "取消"


def test_switching_the_language_switches_the_buttons():
    i18n.set_language("zh")
    i18n.set_language("ko")
    assert _button(QMessageBox.Cancel) == "취소"
    i18n.set_language("zh")
    assert _button(QMessageBox.Cancel) == "取消"
    i18n.set_language("en")
    assert _button(QMessageBox.Cancel) == "Cancel"


def test_input_dialog_buttons_are_translated_too():
    i18n.set_language("zh")
    i18n.set_language("ko")
    dlg = QInputDialog()
    dlg.show()                          # its button box is built when shown
    box = dlg.findChild(QDialogButtonBox)
    assert box.button(QDialogButtonBox.Ok).text() == "확인"
    dlg.close()
