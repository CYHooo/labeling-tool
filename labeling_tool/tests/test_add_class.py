import pytest
import requests
from PyQt5.QtWidgets import QApplication, QDialogButtonBox, QMessageBox

from labeling_tool.api.errors import ViewerApiError
from labeling_tool.core import classes as C
from labeling_tool.core import i18n
from labeling_tool.tests.test_side_panel import BRUSH, SAM, _make_window

_app = QApplication.instance() or QApplication([])

_BAEKTAE = {"classId": 3, "name": "백태",
            "names": {"ko": "백태", "en": "Efflorescence", "zh": "白华"},
            "kind": "area", "color": "#3C8CFF", "builtin": False}
_NAMES = {"ko": "백태", "en": "Efflorescence", "zh": "白华"}


class _Client:
    base_url = "https://viewer.example.com"

    def __init__(self, added=None, error=None, created=True):
        self.added, self.error, self.created, self.calls = added, error, created, []

    def add_class(self, names, color):
        self.calls.append((names, color))
        if self.error:
            raise self.error
        return self.added, self.created

    def list_classes(self):
        return C.ClassRegistry().to_payload()


def _online(win, client, can_add=True):
    win._client = client
    win._apply_class_registry(C.ClassRegistry(can_add=can_add), "ok")


def _messages(monkeypatch):
    """Every message box the window would open, as (kind, text)."""
    shown = []
    for kind in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, kind,
                            lambda *a, _k=kind, **k: shown.append((_k, a[2])))
    return shown


# ------------------------------------------------------------ the dialog
@pytest.fixture
def dialog():
    from labeling_tool.ui.add_class_dialog import AddClassDialog
    made = []

    def make(lang="ko"):
        i18n.set_language(lang)
        made.append(AddClassDialog("#3C8CFF", i18n.tr))
        return made[-1]

    yield make
    for d in made:
        d.close()
        d.deleteLater()
    i18n.set_language("ko")


def test_the_dialog_asks_for_three_names_korean_first(dialog):
    d = dialog()
    form = d.layout()
    edits = [form.itemAt(row, form.FieldRole).widget() for row in range(3)]
    assert edits == [d.name_edits["ko"], d.name_edits["en"], d.name_edits["zh"]]
    assert [form.itemAt(row, form.LabelRole).widget().text() for row in range(4)] == [
        "한국어 이름", "영어 이름", "중국어 이름", "색상"]
    assert all(e.maxLength() == 50 for e in edits)
    assert all(e.text() == "" for e in edits), "nothing is pre-filled"


def test_only_the_korean_name_is_required(dialog):
    d = dialog()
    ok = d.buttons.button(QDialogButtonBox.Ok)
    assert not ok.isEnabled()
    d.name_edits["en"].setText("Efflorescence")
    d.name_edits["zh"].setText("白华")
    assert not ok.isEnabled(), "the other names do not replace the Korean one"
    d.name_edits["ko"].setText("  백태 ")
    assert ok.isEnabled()
    assert d.names() == {"ko": "백태", "en": "Efflorescence", "zh": "白华"}
    assert d.color() == "#3C8CFF"
    d.name_edits["ko"].setText("   ")
    assert not ok.isEnabled()


def test_names_left_out_are_empty(dialog):
    d = dialog()
    d.name_edits["ko"].setText("누수")
    assert d.names() == {"ko": "누수", "en": "", "zh": ""}


@pytest.mark.parametrize("lang", ["ko", "zh", "en"])
def test_the_fields_say_why_korean_is_needed_without_extra_text(dialog, lang):
    from PyQt5.QtWidgets import QLabel
    d = dialog(lang)
    strings = i18n.TRANSLATIONS[lang]
    ko = d.name_edits["ko"]
    assert ko.placeholderText() == strings["class_add_ko_hint"]
    assert ko.toolTip() == strings["class_add_ko_tip"]
    for other in ("en", "zh"):
        assert d.name_edits[other].placeholderText() == strings["class_add_other_hint"]
        assert d.name_edits[other].toolTip() == strings["class_add_other_tip"]
    # the only labels are the four row names: no explanatory line
    assert len(d.findChildren(QLabel)) == 4
    # a placeholder that does not fit would be cut off unseen
    d.show()
    QApplication.processEvents()
    for edit in d.name_edits.values():
        need = edit.fontMetrics().horizontalAdvance(edit.placeholderText())
        assert need <= edit.contentsRect().width() - 8, (lang, edit.placeholderText())


def test_the_dialog_follows_a_language_change(dialog):
    d = dialog("ko")
    assert d.windowTitle() == "종류 추가"
    assert d.buttons.button(QDialogButtonBox.Ok).text() == "추가"
    assert d.buttons.button(QDialogButtonBox.Cancel).text() == "취소"
    i18n.set_language("zh")
    assert d.windowTitle() == "追加种类"
    assert d.layout().itemAt(0, d.layout().LabelRole).widget().text() == "韩文名称"
    assert d.buttons.button(QDialogButtonBox.Ok).text() == "添加"
    d.reject()                                  # closed: no longer listening
    i18n.set_language("en")
    assert d.windowTitle() == "追加种类"


# ------------------------------------------------------------ adding
def test_adding_a_class_selects_it(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    shown = _messages(monkeypatch)
    try:
        client = _Client(added=_BAEKTAE)
        _online(win, client)
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert client.calls == [(_NAMES, "#3C8CFF")]
        assert win.class_registry.ids() == [1, 2, 3]
        assert win.canvas.current_class_id == 3
        assert win._class_picker_brush.current_class() == 3
        assert shown == [], "a new class needs no message"
        assert win.class_registry.can_add, "adding does not take the + away"
    finally:
        win.close()


def test_an_existing_class_is_selected_and_the_user_is_told(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    shown = _messages(monkeypatch)
    try:
        # "efflorescence" is the English name of class 3: the server answers
        # 200 with that class instead of making a new one.
        _online(win, _Client(added=_BAEKTAE, created=False))
        monkeypatch.setattr(win, "_ask_new_class",
                            lambda: ({"ko": "흰 얼룩", "en": "efflorescence", "zh": ""},
                                     "#FFAA00"))
        win._on_add_class()
        assert win.class_registry.ids() == [1, 2, 3]
        assert win.class_registry.get(3).color == "#3C8CFF", "the existing colour"
        assert win.canvas.current_class_id == 3
        assert shown == [("information", i18n.tr("class_add_exists", cat="백태"))]
    finally:
        win.close()


def test_an_existing_builtin_is_selected_too(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    shown = _messages(monkeypatch)
    try:
        spalling = {"classId": 2, "name": "박리", "kind": "area",
                    "color": "#3CE63C", "builtin": True}
        _online(win, _Client(added=spalling, created=False))
        win._set_current_class(1)
        monkeypatch.setattr(win, "_ask_new_class",
                            lambda: ({"ko": "박리", "en": "", "zh": ""}, "#3C8CFF"))
        win._on_add_class()
        assert win.class_registry.ids() == [1, 2]
        assert win.canvas.current_class_id == 2
        assert shown == [("information", i18n.tr("class_add_exists", cat="박리"))]
    finally:
        win.close()


@pytest.mark.parametrize("lang", ["ko", "zh", "en"])
@pytest.mark.parametrize("error, key", [
    (ViewerApiError("NO_CLASS_PERMISSION", "raw text", 403), "class_add_no_permission"),
    (ViewerApiError("CLASS_RETIRED", "raw text", 409), "class_add_retired"),
    (ViewerApiError("CLASS_LIMIT_EXCEEDED", "raw text", 409), "class_add_full"),
])
def test_a_refusal_is_said_plainly(tmp_path, monkeypatch, error, key, lang):
    win = _make_window(tmp_path, monkeypatch)
    shown = _messages(monkeypatch)
    try:
        i18n.set_language(lang)
        _online(win, _Client(error=error))
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert shown == [("warning", i18n.TRANSLATIONS[lang][key])]
        assert "raw text" not in shown[0][1] and "403" not in shown[0][1]
        assert win.class_registry.ids() == [1, 2]
    finally:
        i18n.set_language("ko")
        win.close()


def test_a_lost_permission_takes_the_plus_away(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    _messages(monkeypatch)
    try:
        win._tool_picker.setCurrentIndex(BRUSH)
        _online(win, _Client(error=ViewerApiError("NO_CLASS_PERMISSION", "no", 403)))
        assert not win._class_picker_brush.add_button.isHidden()
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert win._class_picker_brush.add_button.isHidden()
        assert win._class_picker_sam.add_button.isHidden()
    finally:
        win.close()


def test_an_expired_sign_in_is_reported_the_usual_way(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    shown = _messages(monkeypatch)
    try:
        _online(win, _Client(error=ViewerApiError("UNAUTHORIZED", "token", 401)))
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert shown == [("warning", i18n.tr(
            "class_add_failed", error=i18n.tr("err_session_expired")))]
        assert win.class_registry.ids() == [1, 2]
    finally:
        win.close()


@pytest.mark.parametrize("error", [
    requests.ConnectionError("down"),
    ViewerApiError("VALIDATION_ERROR", "bad colour", 400),
])
def test_a_failed_add_shows_why_and_changes_nothing(tmp_path, monkeypatch, error):
    win = _make_window(tmp_path, monkeypatch)
    shown = _messages(monkeypatch)
    try:
        _online(win, _Client(error=error))
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert win.class_registry.ids() == [1, 2]
        assert len(shown) == 1 and shown[0][0] == "warning"
        assert shown[0][1].startswith(i18n.tr("class_add_failed", error=""))
    finally:
        win.close()


def test_cancel_does_nothing(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        client = _Client()
        _online(win, client)
        monkeypatch.setattr(win, "_ask_new_class", lambda: None)
        win._on_add_class()
        assert client.calls == []
    finally:
        win.close()


def test_the_window_asks_with_the_dialog(tmp_path, monkeypatch):
    from labeling_tool.ui import add_class_dialog as D
    win = _make_window(tmp_path, monkeypatch)
    try:
        _online(win, _Client())

        def fill_and_accept(dlg):
            dlg.name_edits["ko"].setText("누수")
            dlg.name_edits["zh"].setText("渗水")
            return dlg.Accepted
        monkeypatch.setattr(D.AddClassDialog, "exec_", fill_and_accept)
        names, color = win._ask_new_class()
        assert names == {"ko": "누수", "en": "", "zh": "渗水"}
        assert color == C.PALETTE[0]
        monkeypatch.setattr(D.AddClassDialog, "exec_", lambda dlg: dlg.Rejected)
        assert win._ask_new_class() is None
    finally:
        win.close()


# ------------------------------------------------------------ the "+"
def _plus_hidden(win):
    return (win._class_picker_brush.add_button.isHidden(),
            win._class_picker_sam.add_button.isHidden())


def test_the_plus_shows_only_when_the_server_allows_adding(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)                 # client=None
    try:
        win._tool_picker.setCurrentIndex(BRUSH)
        assert _plus_hidden(win) == (True, True), "offline"
        win._client = _Client()
        win._apply_class_registry(C.ClassRegistry(can_add=True), "ok")
        assert _plus_hidden(win) == (False, False)
        assert win._class_picker_brush.add_button.toolTip() == i18n.tr("class_add_tip")
        assert win._class_picker_brush.add_button.isVisible()
        # key only / no permission / an older server without the field
        win._apply_class_registry(C.ClassRegistry(can_add=False), "ok")
        assert _plus_hidden(win) == (True, True)
        # the cached list while the server cannot be reached
        win._apply_class_registry(C.ClassRegistry(can_add=True), "offline")
        assert _plus_hidden(win) == (True, True)
        win._apply_class_registry(C.ClassRegistry(can_add=True), "unsupported")
        assert _plus_hidden(win) == (True, True)
        win._client = None
        win._apply_class_registry(C.ClassRegistry(can_add=True), "ok")
        assert _plus_hidden(win) == (True, True)
    finally:
        win.close()


def test_a_hidden_plus_cannot_add(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        client = _Client(added=_BAEKTAE)
        _online(win, client, can_add=False)
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert client.calls == []
    finally:
        win.close()


def test_the_picker_uses_the_room_of_a_hidden_plus(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        win._tool_picker.setCurrentIndex(SAM)
        win._client = _Client()
        widths = {}
        for can_add in (True, False):
            win._apply_class_registry(C.ClassRegistry(can_add=can_add), "ok")
            for _ in range(10):
                QApplication.processEvents()
            widths[can_add] = win._class_picker_sam.combo.width()
        assert widths[False] > widths[True]
    finally:
        win.close()


# ------------------------------------------------------------ sync results
def test_late_sync_result_keeps_a_class_added_meanwhile(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        _online(win, _Client(added=_BAEKTAE))
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert win.class_registry.ids() == [1, 2, 3]
        win._on_class_sync_done(C.ClassRegistry(can_add=True), "ok")
        assert win.class_registry.ids() == [1, 2, 3]
        assert win.class_registry.can_add
    finally:
        win.close()


def _cached_class_3():
    return C.ClassRegistry().with_class(C.LabelClass(
        3, "백태", "area", "#3C8CFF", False))


def test_server_without_class_api_means_builtins_only(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        win._tool_picker.setCurrentIndex(BRUSH)
        win._client = _Client()
        # The cache (from an earlier server) knew class 3.
        win._apply_class_registry(_cached_class_3(), "offline")
        win._on_class_sync_done(C.ClassRegistry(), "unsupported")
        assert win.class_registry.ids() == [1, 2]
        assert win._class_picker_brush.add_button.isHidden()
    finally:
        win.close()


def test_ok_sync_drops_a_cached_class_the_server_no_longer_lists(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        win._apply_class_registry(_cached_class_3(), "offline")
        win._on_class_sync_done(C.ClassRegistry(), "ok")
        assert win.class_registry.ids() == [1, 2]
    finally:
        win.close()


def test_offline_sync_keeps_the_cache_and_classes_added_this_session(tmp_path, monkeypatch):
    win = _make_window(tmp_path, monkeypatch)
    try:
        nusu = {"classId": 4, "name": "누수", "kind": "area",
                "color": "#AA00AA", "builtin": False}
        _online(win, _Client(added=nusu))
        monkeypatch.setattr(win, "_ask_new_class",
                            lambda: ({"ko": "누수", "en": "", "zh": ""}, "#AA00AA"))
        win._on_add_class()
        win._on_class_sync_done(_cached_class_3(), "offline")
        assert win.class_registry.ids() == [1, 2, 3, 4]
    finally:
        win.close()


@pytest.mark.parametrize("error", [None, requests.ConnectionError("down")])
def test_wait_cursor_only_during_the_request(tmp_path, monkeypatch, error):
    from PyQt5.QtCore import Qt
    win = _make_window(tmp_path, monkeypatch)
    _messages(monkeypatch)
    seen = []

    class _Watching(_Client):
        def add_class(self, names, color):
            cur = QApplication.overrideCursor()
            seen.append(cur.shape() if cur else None)
            return super().add_class(names, color)

    try:
        _online(win, _Watching(added=_BAEKTAE, error=error))
        monkeypatch.setattr(win, "_ask_new_class", lambda: (_NAMES, "#3C8CFF"))
        win._on_add_class()
        assert seen == [Qt.WaitCursor]
        assert QApplication.overrideCursor() is None
    finally:
        win.close()


def test_a_dialog_destroyed_without_closing_no_longer_follows_the_language(monkeypatch):
    """Its parent can be destroyed while it is open. PyQt ends the program
    when a slot raises, as one touching a destroyed dialog does (a Mac test
    run died of it)."""
    import sys

    from PyQt5 import sip

    from labeling_tool.core import i18n
    from labeling_tool.ui.add_class_dialog import AddClassDialog
    raised = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: raised.append(a[1]))
    manager = i18n.language_manager()
    before = manager.receivers(manager.languageChanged)
    dialog = AddClassDialog("#FF0000", i18n.tr)
    assert manager.receivers(manager.languageChanged) == before + 1
    sip.delete(dialog)
    manager.languageChanged.emit("en")
    assert raised == []
