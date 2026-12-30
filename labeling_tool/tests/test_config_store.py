"""config.json holds the last signed-in ID and, from versions up to 0.2.27,
the server and its key. The key is still read, never written; the password
is never stored."""
import json

from labeling_tool.ui import dialog_helpers as dh


def test_saving_the_id_keeps_a_key_an_older_version_saved(tmp_path, monkeypatch):
    path = tmp_path / "sub" / "config.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"base": "https://a", "apiKey": "k"}), encoding="utf-8")
    monkeypatch.setattr(dh, "CONFIG_PATH", path)
    dh.save_user_id("admin")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"base": "https://a", "apiKey": "k", "userId": "admin"}
    assert "password" not in json.dumps(data).lower()


def test_a_new_pc_saves_the_id_and_nothing_else(tmp_path, monkeypatch):
    monkeypatch.setattr(dh, "CONFIG_PATH", tmp_path / "config.json")
    dh.save_user_id("kim")
    assert dh.load_config() == {"userId": "kim"}


def test_nothing_can_write_a_key_any_more():
    """No screen asks for one; the function that saved it is gone."""
    assert not hasattr(dh, "save_config")
