"""macOS is its own platform (two of them): names, paths, build info."""
import json
import sys
from pathlib import Path

import pytest

from labeling_tool.core import app_paths
from labeling_tool.update import checker, version


def _mac(monkeypatch, machine):
    monkeypatch.setattr(checker.sys, "platform", "darwin")
    monkeypatch.setattr(checker.platform_module, "machine", lambda: machine)


@pytest.mark.parametrize("machine, expected", [
    ("arm64", checker.MAC_ARM), ("x86_64", checker.MAC_INTEL)])
def test_each_mac_architecture_is_a_platform(monkeypatch, machine, expected):
    _mac(monkeypatch, machine)
    assert checker.current_platform() == expected
    assert checker.is_mac()


def test_other_platforms_are_not_mac():
    assert not checker.is_mac(checker.WINDOWS) and not checker.is_mac(checker.LINUX)


def test_mac_package_names():
    assert checker.full_asset_name("0.3.0", checker.MAC_ARM) == \
        "LM_LabelingTool-v0.3.0-macos14-arm64.dmg"
    assert checker.full_asset_name("0.3.0", checker.MAC_INTEL) == \
        "LM_LabelingTool-v0.3.0-macos14-x86_64.dmg"


def test_mac_has_no_app_layer_zip():
    with pytest.raises(ValueError):
        checker.update_asset_name("0.3.0", "r1", checker.MAC_ARM)


def _published(monkeypatch, *platforms):
    names = [checker.full_asset_name("9.0.0", p) for p in platforms]
    release = {"tag_name": "v9.0.0", "body": "", "assets": [
        {"name": n, "browser_download_url": n, "size": 5}
        for n in [*names, checker.SUMS_ASSET]]}
    sums = "\n".join(f"{'a' * 64}  {n}" for n in names)
    monkeypatch.setattr(checker, "_read", lambda _o, url, _t: (
        sums if url == checker.SUMS_ASSET else json.dumps(release)))


def test_a_mac_is_offered_its_own_dmg(monkeypatch):
    _published(monkeypatch, checker.WINDOWS, checker.LINUX, checker.MAC_ARM)
    info = checker.find_update("0.1.0", "full", runtime="r12345678",
                               platform=checker.MAC_ARM)
    assert (info.kind, info.asset_name) == (
        "full", checker.full_asset_name("9.0.0", checker.MAC_ARM))


@pytest.mark.parametrize("system, offered", [
    ("13.7.1", False), ("14.0", True), ("26.1", True), ("10.16", True), ("", True)])
def test_a_mac_too_old_for_the_package_is_offered_nothing(monkeypatch, system, offered):
    _published(monkeypatch, checker.WINDOWS, checker.MAC_ARM)
    monkeypatch.setattr(checker.platform_module, "mac_ver", lambda: (system, ("", "", ""), ""))
    info = checker.find_update("0.1.0", "full", platform=checker.MAC_ARM)
    assert (info is not None) == offered


def test_a_later_release_that_needs_a_newer_macos_is_understood(monkeypatch):
    monkeypatch.setattr(checker.platform_module, "mac_ver", lambda: ("15.2", ("", "", ""), ""))
    names = ["LM_LabelingTool-v9.0.0-macos26-arm64.dmg"]
    assert checker._mac_dmg(names, "9.0.0", checker.MAC_ARM) is None


def test_installs_up_to_v0_2_25_do_not_find_the_new_dmg():
    """They look for this name, and would install it without checking macOS."""
    assert checker.full_asset_name("0.2.26", checker.MAC_ARM) != \
        "LM_LabelingTool-v0.2.26-macos-arm64.dmg"


@pytest.mark.parametrize("variant", ["production", "full"])
def test_an_installed_intel_mac_is_offered_nothing(monkeypatch, variant):
    """Its packages ended with v0.2.24. It must stay quiet and never take the
    Apple Silicon dmg, which would replace the app with one that cannot run."""
    _published(monkeypatch, checker.WINDOWS, checker.LINUX, checker.MAC_ARM)
    assert checker.find_update("0.2.24", variant, platform=checker.MAC_INTEL) is None


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    """A frozen app running from LM_LabelingTool.app."""
    app = tmp_path / "Applications" / "LM_LabelingTool.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir()
    exe = app / "Contents" / "MacOS" / "LM_LabelingTool"
    exe.touch()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))     # Windows
    return app


def test_user_data_lives_in_library(bundle, tmp_path):
    lib = tmp_path / "home" / "Library"
    assert app_paths.user_data_home() == lib / "Application Support" / app_paths.APP_DIR_NAME
    assert app_paths.user_cache_home() == lib / "Caches" / app_paths.APP_DIR_NAME


def test_the_bundle_and_its_build_info_are_found(bundle):
    assert app_paths.mac_bundle() == bundle.resolve()
    (bundle / "Contents" / "Resources" / "build-info.json").write_text(
        json.dumps({"version": "0.3.0", "variant": "production"}), encoding="utf-8")
    info = version.read_build_info()
    assert info.version == "0.3.0" and info.variant == "production"
    assert info.is_release_build


def test_no_bundle_from_source_or_elsewhere(monkeypatch):
    assert app_paths.mac_bundle() is None
    monkeypatch.setattr(sys, "platform", "darwin")
    assert app_paths.mac_bundle() is None
    assert app_paths.build_info_dir() == Path(app_paths.app_home())


@pytest.mark.parametrize("platform, styles", [
    ("darwin", ["Fusion"]), ("linux", []), ("win32", [])])
def test_only_macos_gets_the_fusion_style(platform, styles):
    """Native Mac widgets are larger than the panel was laid out for, and
    ignore parts of the dark theme."""
    from labeling_tool.app import apply_widget_style

    class App:
        def __init__(self):
            self.styles = []

        def setStyle(self, name):
            self.styles.append(name)

    app = App()
    apply_widget_style(app, platform)
    assert app.styles == styles
