"""macOS self-update: mount the dmg, copy, verify, swap, clean up.

Runs anywhere: hdiutil / ditto / codesign / open are replaced by FakeMac,
which acts them out on real directories under tmp_path."""
import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from labeling_tool.update import mac


def make_app(path: Path, version: str) -> Path:
    """A minimal LM_LabelingTool.app carrying `version`."""
    (path / "Contents" / "MacOS").mkdir(parents=True)
    (path / "Contents" / "MacOS" / "LM_LabelingTool").write_text("#!binary " + version)
    (path / "Contents" / "Resources").mkdir()
    (path / "Contents" / "Resources" / "build-info.json").write_text(
        json.dumps({"version": version, "variant": "full"}))
    (path / "Contents" / "Info.plist").write_text("<plist/>")
    return path


def version_of(app: Path) -> str:
    return json.loads((app / "Contents" / "Resources" / "build-info.json").read_text())["version"]


class FakeMac:
    """Stands in for subprocess.run: records every command and plays the
    part of hdiutil / ditto / codesign / open on plain directories."""

    def __init__(self, dmg_content: Path, fail=(), raises=None):
        self.dmg_content = dmg_content
        self.fail = dict.fromkeys(fail, "boom") if not isinstance(fail, dict) else dict(fail)
        self.raises = raises or {}
        self.calls: list[list[str]] = []
        self.mounted: list[Path] = []

    def step(self, cmd) -> str:
        if cmd[0] == "hdiutil":
            return "detach-force" if "-force" in cmd else cmd[1]
        return cmd[0]

    def __call__(self, cmd, **kwargs):
        self.calls.append(list(cmd))
        step = self.step(cmd)
        if step in self.raises:
            raise self.raises[step]
        if step in self.fail:
            if step == "ditto":
                Path(cmd[2]).mkdir()          # a copy that died half way
                (Path(cmd[2]) / "partial").write_text("x")
            return SimpleNamespace(returncode=1, stdout="", stderr=self.fail[step])
        if step == "attach":
            mount = Path(cmd[cmd.index("-mountpoint") + 1])
            shutil.copytree(self.dmg_content, mount, dirs_exist_ok=True)
            self.mounted.append(mount)
        elif step in ("detach", "detach-force"):
            mount = Path(cmd[-1])
            for child in mount.iterdir():
                shutil.rmtree(child) if child.is_dir() else child.unlink()
            self.mounted.remove(mount)
        elif step == "ditto":
            shutil.copytree(cmd[1], cmd[2], symlinks=True)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def steps(self) -> list[str]:
        return [self.step(c) for c in self.calls]


@pytest.fixture
def setup(tmp_path):
    """An installed v1.0.0, a "dmg" holding v1.0.1, and a work directory."""
    apps = tmp_path / "Applications"
    apps.mkdir()
    bundle = make_app(apps / mac.APP_NAME, "1.0.0")
    content = tmp_path / "dmg-content"
    make_app(content / mac.APP_NAME, "1.0.1")
    work = tmp_path / "work"
    work.mkdir()
    dmg = work / "LM_LabelingTool-v1.0.1-macos-arm64.dmg"
    dmg.write_bytes(b"dmg")
    return SimpleNamespace(apps=apps, bundle=bundle, content=content, work=work,
                           dmg=dmg, run=FakeMac(content))


def no_exchange(a, b):
    """The volume has no atomic swap: install_dmg falls back to two renames."""
    return False


def install(setup, version="1.0.1", exchange=no_exchange, runner=None):
    return mac.install_dmg(setup.dmg, setup.bundle, version, work_dir=setup.work,
                           runner=runner or setup.run, exchange=exchange)


# ------------------------------------------------------------------ success

def test_a_dmg_replaces_the_installed_app(setup):
    install(setup)
    assert version_of(setup.bundle) == "1.0.1"
    assert version_of(mac.backup_path(setup.bundle)) == "1.0.0"
    assert not mac.staging_path(setup.bundle).exists()
    assert setup.run.steps() == ["attach", "ditto", "codesign", "detach"]
    assert setup.run.mounted == []
    # The private mount point is gone; the dmg is the caller's to delete.
    assert sorted(p.name for p in setup.work.iterdir()) == [setup.dmg.name]


def test_the_commands_are_the_ones_the_design_names(setup):
    install(setup)
    attach, ditto, codesign, detach = setup.run.calls
    mount = attach[attach.index("-mountpoint") + 1]
    assert attach[:2] == ["hdiutil", "attach"] and attach[-1] == str(setup.dmg)
    assert {"-nobrowse", "-readonly"} <= set(attach)
    assert Path(mount).parent == setup.work
    staging = mac.staging_path(setup.bundle)
    assert ditto == ["ditto", str(Path(mount) / mac.APP_NAME), str(staging)]
    assert codesign == ["codesign", "--verify", "--deep", "--strict", str(staging)]
    assert detach == ["hdiutil", "detach", mount]


def test_the_copy_lands_beside_the_installed_app(setup):
    # Same directory = same volume, so the renames that follow are atomic.
    assert mac.staging_path(setup.bundle).parent == setup.bundle.parent
    assert mac.backup_path(setup.bundle).parent == setup.bundle.parent
    # Still bundles by name (codesign), and the half-made copy is hidden.
    assert mac.staging_path(setup.bundle).name.startswith(".")
    assert mac.staging_path(setup.bundle).suffix == ".app"
    assert mac.backup_path(setup.bundle).suffix == ".app"


def test_an_atomic_exchange_is_used_when_the_volume_has_one(setup):
    seen = []

    def exchange(a, b):
        seen.append((a, b))
        hold = a.with_name("hold")
        os.rename(a, hold)
        os.rename(b, a)
        os.rename(hold, b)
        return True

    install(setup, exchange=exchange)
    assert seen == [(mac.staging_path(setup.bundle), setup.bundle)]
    assert version_of(setup.bundle) == "1.0.1"
    assert version_of(mac.backup_path(setup.bundle)) == "1.0.0"
    assert not mac.staging_path(setup.bundle).exists()


def test_leftovers_of_an_earlier_attempt_are_replaced(setup):
    make_app(mac.staging_path(setup.bundle), "0.9.0")
    make_app(mac.backup_path(setup.bundle), "0.8.0")
    install(setup)
    assert version_of(setup.bundle) == "1.0.1"
    assert version_of(mac.backup_path(setup.bundle)) == "1.0.0"


# ------------------------------------------------------------ failing steps

def assert_untouched(setup):
    """The user still has exactly the app they had, and nothing is left."""
    assert version_of(setup.bundle) == "1.0.0"
    assert sorted(p.name for p in setup.apps.iterdir()) == [mac.APP_NAME]
    assert setup.run.mounted == []
    assert sorted(p.name for p in setup.work.iterdir()) == [setup.dmg.name]


def test_a_dmg_that_does_not_mount_changes_nothing(setup):
    setup.run.fail = {"attach": "hdiutil: attach failed - image not recognized"}
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.MOUNT
    assert "image not recognized" in str(err.value)
    assert setup.run.steps() == ["attach"]        # nothing to detach
    assert_untouched(setup)


def test_a_dmg_without_the_app_changes_nothing(setup):
    shutil.rmtree(setup.content / mac.APP_NAME)
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.COPY
    assert setup.run.steps() == ["attach", "detach"]
    assert_untouched(setup)


def test_a_failed_copy_is_removed(setup):
    setup.run.fail = {"ditto": "ditto: No space left on device"}
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.COPY
    assert "No space left" in str(err.value)
    assert setup.run.steps() == ["attach", "ditto", "detach"]
    assert_untouched(setup)


def test_a_copy_with_a_broken_signature_is_not_installed(setup):
    setup.run.fail = {"codesign": "a sealed resource is missing or invalid"}
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.VERIFY
    assert "sealed resource" in str(err.value)
    assert_untouched(setup)


def test_a_copy_of_another_version_is_not_installed(setup):
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup, version="1.0.2")
    assert err.value.reason == mac.VERSION
    assert "1.0.1" in str(err.value) and "1.0.2" in str(err.value)
    assert_untouched(setup)


def test_a_copy_without_its_executable_is_not_installed(setup):
    (setup.content / mac.APP_NAME / "Contents" / "MacOS" / "LM_LabelingTool").unlink()
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.VERIFY
    assert_untouched(setup)


@pytest.mark.parametrize("step, reason", [
    ("attach", mac.MOUNT), ("ditto", mac.COPY), ("codesign", mac.VERIFY)])
@pytest.mark.parametrize("exc", [
    FileNotFoundError(2, "No such file or directory"),
    subprocess.TimeoutExpired("tool", 1)])
def test_a_tool_that_is_missing_or_hangs_fails_its_step(setup, step, reason, exc):
    setup.run.raises = {step: exc}
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == reason
    assert_untouched(setup)


def test_a_stuck_volume_is_detached_by_force(setup):
    setup.run.fail = {"detach": "hdiutil: couldn't unmount: Resource busy"}
    install(setup)
    assert setup.run.steps() == ["attach", "ditto", "codesign", "detach", "detach-force"]
    assert version_of(setup.bundle) == "1.0.1"
    assert setup.run.mounted == []


def test_a_volume_that_will_not_detach_does_not_fail_a_finished_update(setup):
    setup.run.raises = {"detach": OSError("gone"), "detach-force": OSError("gone")}
    install(setup)
    assert version_of(setup.bundle) == "1.0.1"


# ------------------------------------------------------------------- the swap

def _failing_rename(monkeypatch, refuse):
    """os.rename that raises for the (src, dst) pairs `refuse` accepts."""
    real = os.rename

    def rename(src, dst):
        if refuse(Path(src), Path(dst)):
            raise PermissionError(1, "Operation not permitted", str(dst))
        real(src, dst)

    monkeypatch.setattr(mac.os, "rename", rename)


def test_the_old_app_is_put_back_when_the_new_one_cannot_move_in(setup, monkeypatch):
    staging = mac.staging_path(setup.bundle)
    _failing_rename(monkeypatch, lambda src, dst: src == staging)
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.SWAP
    assert_untouched(setup)


def test_an_app_that_cannot_be_moved_aside_changes_nothing(setup, monkeypatch):
    _failing_rename(monkeypatch, lambda src, dst: src == setup.bundle)
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.SWAP
    assert_untouched(setup)


def test_a_failed_roll_back_names_where_the_app_went(setup, monkeypatch):
    staging, backup = mac.staging_path(setup.bundle), mac.backup_path(setup.bundle)
    _failing_rename(monkeypatch, lambda src, dst: src in (staging, backup))
    with pytest.raises(mac.MacUpdateError) as err:
        install(setup)
    assert err.value.reason == mac.ROLLBACK
    assert err.value.path == backup
    # Both copies stay: the old one is the user's only working app now.
    assert version_of(backup) == "1.0.0"
    assert version_of(staging) == "1.0.1"
    assert setup.run.mounted == []


# ------------------------------------------------------------------ preflight

def test_preflight_passes_for_a_writable_install(setup):
    assert mac.preflight(setup.bundle) is None


def test_preflight_names_app_translocation():
    bundle = Path("/private/var/folders/ab/T/AppTranslocation/1234-ABCD/d/LM_LabelingTool.app")
    assert mac.preflight(bundle, can_write=lambda p: False,
                         is_read_only=lambda p: True) == mac.TRANSLOCATED


def test_preflight_names_a_mounted_disk_image():
    bundle = Path("/Volumes/LM_LabelingTool/LM_LabelingTool.app")
    assert mac.preflight(bundle, can_write=lambda p: False,
                         is_read_only=lambda p: True) == mac.DISK_IMAGE
    # hdiutil can mount elsewhere, and a volume can refuse writes without
    # reporting itself read-only.
    assert mac.preflight(Path("/tmp/m/LM_LabelingTool.app"), can_write=lambda p: False,
                         is_read_only=lambda p: True) == mac.DISK_IMAGE
    assert mac.preflight(bundle, can_write=lambda p: False,
                         is_read_only=lambda p: False) == mac.DISK_IMAGE


def test_preflight_allows_a_writable_external_drive():
    bundle = Path("/Volumes/Work/Applications/LM_LabelingTool.app")
    assert mac.preflight(bundle, can_write=lambda p: True,
                         is_read_only=lambda p: False) is None


def test_preflight_names_a_folder_the_user_cannot_write(setup):
    asked = []
    assert mac.preflight(setup.bundle, can_write=lambda p: asked.append(p) or False,
                         is_read_only=lambda p: False) == mac.NOT_WRITABLE
    assert asked == [setup.apps]


@pytest.mark.skipif(getattr(os, "geteuid", lambda: 0)() == 0, reason="root may write anywhere")
def test_preflight_checks_the_real_folder(setup):
    setup.apps.chmod(0o555)
    try:
        assert mac.preflight(setup.bundle) == mac.NOT_WRITABLE
    finally:
        setup.apps.chmod(0o755)


def test_a_previous_version_does_not_update_itself(setup):
    """It would install the new version under its own backup name and leave
    a "-previous-previous" copy nothing ever removes."""
    previous = mac.backup_path(setup.bundle)
    assert mac.preflight(previous, can_write=lambda p: True,
                         is_read_only=lambda p: False) == mac.PREVIOUS_COPY


def test_preflight_without_a_bundle():
    assert mac.preflight(None) == mac.NO_BUNDLE


def test_every_preflight_reason_is_distinct():
    reasons = [mac.TRANSLOCATED, mac.DISK_IMAGE, mac.NOT_WRITABLE, mac.NO_BUNDLE]
    assert len(set(reasons)) == 4


# -------------------------------------------------------- next start: cleanup

def test_cleanup_removes_the_previous_version_and_a_stale_copy(setup):
    make_app(mac.backup_path(setup.bundle), "0.9.0")
    make_app(mac.staging_path(setup.bundle), "1.0.1")
    (setup.apps / "Other.app").mkdir()
    mac.cleanup(setup.bundle)
    assert sorted(p.name for p in setup.apps.iterdir()) == [mac.APP_NAME, "Other.app"]
    assert version_of(setup.bundle) == "1.0.0"


def test_cleanup_leaves_an_update_being_installed_alone(setup):
    """The delayed clean-up of the last update can come due while the next
    one is copying: it deleted the copy, and the update failed."""
    def exchange(a, b):                 # the copy is complete and verified
        mac.cleanup(setup.bundle)
        assert version_of(mac.staging_path(setup.bundle)) == "1.0.1"
        return no_exchange(a, b)

    install(setup, exchange=exchange)
    assert version_of(setup.bundle) == "1.0.1"


def test_an_install_waits_for_a_running_cleanup(setup, monkeypatch):
    import threading
    make_app(mac.backup_path(setup.bundle), "0.9.0")
    started, go_on = threading.Event(), threading.Event()
    real = mac._remove

    def slow(path):
        if threading.current_thread() is cleaner:
            started.set()
            go_on.wait(5)
        real(path)

    monkeypatch.setattr(mac, "_remove", slow)
    cleaner = threading.Thread(target=mac.cleanup, args=(setup.bundle,))
    installer = threading.Thread(target=install, args=(setup,))
    cleaner.start()
    assert started.wait(5)
    installer.start()
    installer.join(0.2)
    assert setup.run.calls == []
    go_on.set()
    cleaner.join(5)
    installer.join(5)
    assert version_of(setup.bundle) == "1.0.1"
    assert version_of(mac.backup_path(setup.bundle)) == "1.0.0"


def test_cleanup_with_nothing_left_over(setup):
    mac.cleanup(setup.bundle)
    assert version_of(setup.bundle) == "1.0.0"


def test_cleanup_never_raises(setup, monkeypatch):
    make_app(mac.backup_path(setup.bundle), "0.9.0")

    def denied(*a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(mac.shutil, "rmtree", denied)
    mac.cleanup(setup.bundle)


def test_the_previous_version_never_deletes_the_app_in_place(setup):
    # Someone opened the kept previous version while the new one is installed.
    backup = make_app(mac.backup_path(setup.bundle), "0.9.0")
    make_app(mac.staging_path(setup.bundle), "1.0.1")
    mac.cleanup(backup)
    assert version_of(setup.bundle) == "1.0.0"
    assert backup.exists()
    assert mac.restore_displaced(backup) is None      # the app is in place


def test_a_previous_version_left_alone_moves_back_into_place(setup):
    # A crash between the two renames: only the previous version is left.
    backup = mac.backup_path(setup.bundle)
    os.rename(setup.bundle, backup)
    assert mac.restore_displaced(backup) == setup.bundle
    assert version_of(setup.bundle) == "1.0.0"
    assert not backup.exists()


def test_an_app_in_place_is_not_displaced(setup):
    assert mac.restore_displaced(setup.bundle) is None
    assert version_of(setup.bundle) == "1.0.0"


def test_a_move_back_that_fails_does_not_raise(setup, monkeypatch):
    backup = mac.backup_path(setup.bundle)
    os.rename(setup.bundle, backup)
    _failing_rename(monkeypatch, lambda src, dst: True)
    assert mac.restore_displaced(backup) is None
    assert backup.exists()


# ------------------------------------------------------------------- relaunch

def test_relaunch_opens_a_new_instance(setup):
    assert mac.relaunch(setup.bundle, runner=setup.run) is True
    assert setup.run.calls == [["open", "-n", str(setup.bundle)]]


def test_relaunch_reports_a_failure_instead_of_raising(setup):
    setup.run.fail = {"open": "LSOpenURLsWithRole() failed"}
    assert mac.relaunch(setup.bundle, runner=setup.run) is False
    setup.run.fail, setup.run.raises = {}, {"open": FileNotFoundError(2, "open")}
    assert mac.relaunch(setup.bundle, runner=setup.run) is False


@pytest.mark.parametrize("system, needed, ok", [
    ((13, 7), "14.0", False), ((14, 0), "14.0", True), ((26, 1), "14.0", True),
    ((), "14.0", True), ((13, 7), None, True)])
def test_a_package_for_a_newer_macos_is_not_installed(tmp_path, monkeypatch, system, needed, ok):
    import plistlib
    app = make_app(tmp_path / "LM_LabelingTool.app", "9.0.0")
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(
        {"LSMinimumSystemVersion": needed} if needed else {}))
    monkeypatch.setattr(mac, "macos_version", lambda: system)
    monkeypatch.setattr(mac, "_run", lambda *a: None)
    if ok:
        mac.verify_bundle(app, "9.0.0")
    else:
        with pytest.raises(mac.MacUpdateError, match="needs macOS 14.0"):
            mac.verify_bundle(app, "9.0.0")
