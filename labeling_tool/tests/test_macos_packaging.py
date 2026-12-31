"""The macOS packages: one .app in one dmg per architecture, built by
packaging/ci/macos-build.sh from packaging/labeling_tool.spec in
.github/workflows/macos.yml.

Nothing here needs a Mac. What only a macOS runner can show (the bundle
starts, codesign accepts it, the dmg mounts) is checked by the build script
itself; these tests hold the parts that can be wrong before a run starts.
Design: docs/superpowers/specs/2026-12-22-macos-support-design.md.
"""
import importlib.util
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
RESOURCES = REPO / "labeling_tool" / "resources"
ICNS = RESOURCES / "icon.icns"


def _load_make_icon():
    spec = importlib.util.spec_from_file_location(
        "make_icon", REPO / "packaging" / "make_icon.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---- icon.icns ---------------------------------------------------------------

def _icns_entries(data: bytes) -> dict[bytes, bytes]:
    """{type: payload} of an ICNS file, read without Pillow so the test does
    not check the writer with its own reader."""
    assert data[:4] == b"icns"
    assert struct.unpack(">I", data[4:8])[0] == len(data)
    entries, pos = {}, 8
    while pos < len(data):
        kind, size = data[pos:pos + 4], struct.unpack(">I", data[pos + 4:pos + 8])[0]
        entries[kind] = data[pos + 8:pos + size]
        pos += size
    return entries


def test_the_icns_is_committed_with_every_size_macos_asks_for():
    entries = _icns_entries(ICNS.read_bytes())
    # ic07-ic10: 128, 256, 512, 1024; ic11-ic14: the @2x of 16, 32, 128, 256.
    expected = {b"ic07": 128, b"ic08": 256, b"ic09": 512, b"ic10": 1024,
                b"ic11": 32, b"ic12": 64, b"ic13": 256, b"ic14": 512}
    for kind, px in expected.items():
        payload = entries[kind]
        assert payload[:8] == b"\x89PNG\r\n\x1a\n", kind
        width, height = struct.unpack(">II", payload[16:24])
        assert (width, height) == (px, px), kind


def test_the_icns_keeps_apples_margin_around_the_mark():
    """macOS draws the icon edge to edge in its slot: without the template's
    transparent margin it looks a size larger than its neighbours."""
    img = Image.open(ICNS)
    img.load()
    img = img.convert("RGBA")
    assert img.size == (1024, 1024)
    left, top, right, bottom = img.getchannel("A").getbbox()
    assert 90 <= left <= 110 and 90 <= top <= 110
    assert 914 <= right <= 934 and 914 <= bottom <= 934
    assert img.getpixel((512, 512))[3] == 255
    assert img.getpixel((2, 2))[3] == 0


def test_make_icon_writes_the_icns_beside_the_other_icons():
    make_icon = _load_make_icon()
    assert make_icon.ICNS_SIZES == (32, 64, 128, 256, 512, 1024)
    source = (REPO / "packaging" / "make_icon.py").read_text(encoding="utf-8")
    assert 'resources / "icon.icns"' in source


def test_make_icon_reproduces_the_committed_icns(tmp_path):
    """The committed file is this script's output, not a hand-made one. The
    font it draws with is a Linux path and its revision moves antialiased
    edges, so this compares structure and pixels with a tolerance."""
    make_icon = _load_make_icon()
    if not Path(make_icon.FONT).is_file():
        pytest.skip(f"{make_icon.FONT} not installed")
    from PIL import ImageChops
    out = tmp_path / "icon.icns"
    make_icon.write_icns(out)
    fresh, shipped = _icns_entries(out.read_bytes()), _icns_entries(ICNS.read_bytes())
    assert list(fresh) == list(shipped)
    a, b = Image.open(out), Image.open(ICNS)
    a.load(), b.load()
    diff = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
    assert max(high for _, high in (band.getextrema() for band in diff.split())) <= 64


# ---- labeling_tool.spec ------------------------------------------------------
SPEC = REPO / "packaging" / "labeling_tool.spec"


def _run_spec(monkeypatch, platform_name, machine="x86_64", env=None, text=None,
              binaries=()):
    """Execute the spec with recording stand-ins for PyInstaller's build
    classes and collectors, as if on `platform_name`. Returns {class name:
    (args, kwargs)}; a class the spec never calls is absent."""
    hooks = pytest.importorskip("PyInstaller.utils.hooks")
    import platform
    import sys
    from types import SimpleNamespace

    monkeypatch.setattr(hooks, "collect_submodules",
                        lambda pkg, filter=None: [f"{pkg}.sub"])
    monkeypatch.setattr(hooks, "collect_dynamic_libs", lambda pkg: [("webgpu-plugin", pkg)])
    monkeypatch.setattr(sys, "platform", platform_name)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.delenv("LT_VERSION", raising=False)
    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)

    calls = {}

    def recorder(kind):
        def build(*args, **kwargs):
            assert kind not in calls, f"{kind} called twice"
            calls[kind] = (args, kwargs)
            return SimpleNamespace(kind=kind, pure=f"{kind}.pure", scripts=f"{kind}.scripts",
                                   binaries=list(binaries), datas=f"{kind}.datas")
        return build

    scope = {kind: recorder(kind) for kind in ("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE")}
    scope["SPECPATH"] = str(REPO / "packaging")
    exec(compile(text or SPEC.read_text(encoding="utf-8"), str(SPEC), "exec"), scope)
    return calls


@pytest.mark.parametrize("platform_name", ["linux", "win32"])
def test_off_macos_the_spec_hands_pyinstaller_what_it_always_did(
        monkeypatch, tmp_path, platform_name):
    """The Windows and Linux runtime ids hash the bundle's paths and sizes:
    a changed argument here is a full update for every user. LT_VERSION is
    set to show it is not even read."""
    import sys
    runtime = ["vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll"]
    for name in runtime:
        (tmp_path / name).touch()
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    calls = _run_spec(monkeypatch, platform_name, machine="arm64",
                      env={"LT_VERSION": "v9.9.9"})
    assert set(calls) == {"Analysis", "PYZ", "EXE", "COLLECT"}, "BUNDLE is macOS only"

    args, kwargs = calls["Analysis"]
    assert args == ([str(REPO / "labeling_tool" / "app.py")],)
    assert set(kwargs) == {"pathex", "binaries", "datas", "hiddenimports",
                           "noarchive"}
    assert kwargs["binaries"] == [("webgpu-plugin", "onnxruntime_ep_webgpu")] + (
        [(str(tmp_path / name), ".") for name in runtime] if platform_name == "win32" else [])
    assert kwargs["pathex"] == [str(REPO)] and kwargs["noarchive"] is True
    assert kwargs["hiddenimports"] == ["labeling_tool.sub"]
    resources = REPO / "labeling_tool" / "resources"
    assert kwargs["datas"] == (
        [(str(REPO / "labeling_tool" / "models" / "sam" / "*.onnx"), str(Path("models") / "sam")),
         (str(REPO / "labeling_tool" / "models" / "sam" / "*.npz"), str(Path("models") / "sam"))]
        + [(str(resources / f"icon-{px}.png"), str(Path("labeling_tool") / "resources"))
           for px in (16, 32, 48, 256)]
        + [(str(resources / "icons" / "*.svg"), str(Path("labeling_tool") / "resources" / "icons")),
           (str(resources / "icons" / "LICENSE-*.txt"),
            str(Path("labeling_tool") / "resources" / "icons")),
           (str(resources / "qt" / "*.qm"), str(Path("labeling_tool") / "resources" / "qt"))])

    assert calls["PYZ"] == (("Analysis.pure",), {})
    args, kwargs = calls["EXE"]
    assert args[1:] == ("Analysis.scripts", [])
    assert kwargs == {"exclude_binaries": True, "name": "LM_LabelingTool", "console": False,
                      "upx": False, "icon": str(resources / "icon.ico")}
    args, kwargs = calls["COLLECT"]
    assert args[1:] == ([], "Analysis.datas")
    assert kwargs == {"strip": False, "upx": False, "name": "LM_LabelingTool"}


@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_on_macos_the_spec_builds_the_app_bundle(monkeypatch, arch):
    calls = _run_spec(monkeypatch, "darwin", machine=arch, env={"LT_VERSION": "v0.2.24"})
    exe = calls["EXE"][1]
    assert exe["target_arch"] == arch
    assert exe["icon"] == str(ICNS) and exe["console"] is False

    args, bundle = calls["BUNDLE"]
    assert [a.kind for a in args] == ["COLLECT"]
    assert bundle["name"] == "LM_LabelingTool.app"
    assert bundle["icon"] == str(ICNS)
    assert bundle["bundle_identifier"] == "com.lastmile.labelingtool"
    assert bundle["version"] == "0.2.24"
    plist = bundle["info_plist"]
    assert plist["CFBundleVersion"] == "0.2.24"
    assert plist["LSMinimumSystemVersion"] == "14.0"
    assert plist["NSHighResolutionCapable"] is True
    # dark-mode-safe: one appearance whatever the system setting
    assert plist["NSRequiresAquaSystemAppearance"] is True


@pytest.mark.parametrize("lt_version, plist_version", [
    ("v0.2.24", "0.2.24"), ("1.3", "1.3"), ("dev-abc1234", "0.0.0"), (None, "0.0.0"),
])
def test_the_plist_version_is_dotted_integers_or_zero(monkeypatch, lt_version, plist_version):
    """A dev build's "dev-<sha>" is not a version Launch Services accepts;
    the app reads its real version from build-info.json either way."""
    env = {"LT_VERSION": lt_version} if lt_version else {}
    bundle = _run_spec(monkeypatch, "darwin", machine="arm64", env=env)["BUNDLE"][1]
    assert bundle["version"] == plist_version
    assert bundle["info_plist"]["CFBundleVersion"] == plist_version


def test_the_bundle_identifier_matches_nothing_else_in_the_repo_by_accident():
    """One identifier, defined once: macOS keys preferences, the quarantine
    record and the updater's own checks on it."""
    assert SPEC.read_text(encoding="utf-8").count("com.lastmile.labelingtool") == 1


# ---- where the code looks for its data inside the .app -----------------------

@pytest.mark.skipif(os.name == "nt", reason="builds the bundle's symlinks")
def test_the_app_finds_its_data_through_the_bundles_cross_links(tmp_path, monkeypatch):
    """PyInstaller's BUNDLE puts data -- the noarchive .pyc files, icons,
    ONNX models -- under Contents/Resources and links each data-only
    directory into Contents/Frameworks, which is sys._MEIPASS and where
    modules are imported from (PyInstaller/building/osx.py,
    _process_bundle_toc). app_paths has to come out at real files from both
    of its starting points: its own __file__ and _MEIPASS."""
    app = tmp_path / "LM_LabelingTool.app"
    resources, frameworks = app / "Contents" / "Resources", app / "Contents" / "Frameworks"
    package = resources / "labeling_tool"
    (package / "core").mkdir(parents=True)
    (package / "resources" / "icons").mkdir(parents=True)
    (resources / "models" / "sam").mkdir(parents=True)
    frameworks.mkdir()
    (app / "Contents" / "MacOS").mkdir()
    shutil.copy2(REPO / "labeling_tool" / "core" / "app_paths.py", package / "core" / "app_paths.py")
    for data in (package / "resources" / "icon-16.png", package / "resources" / "icons" / "download.svg",
                 resources / "models" / "sam" / "encoder.onnx", resources / "build-info.json"):
        data.write_bytes(b"x")
    (frameworks / "labeling_tool").symlink_to("../Resources/labeling_tool")
    (frameworks / "models").symlink_to("../Resources/models")

    # imported the way the frozen app imports it: by its path under _MEIPASS
    spec = importlib.util.spec_from_file_location(
        "app_paths_in_bundle", frameworks / "labeling_tool" / "core" / "app_paths.py")
    bundled = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bundled)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(frameworks), raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "executable", str(app / "Contents" / "MacOS" / "LM_LabelingTool"))

    assert bundled.resource_path("icon-16.png").is_file()
    assert bundled.resource_path("icons/download.svg").is_file()
    assert bundled.bundled_path("models", "sam", "encoder.onnx").is_file()
    assert bundled.mac_bundle() == app.resolve()
    assert bundled.build_info_dir() == app.resolve() / "Contents" / "Resources"
    assert (bundled.build_info_dir() / "build-info.json").is_file()
    # writable state never lands in the signed bundle
    for writable in (bundled.user_data_home(), bundled.user_cache_home()):
        assert app.resolve() not in writable.parents


# ---- packaging/ci/macos-build.sh ---------------------------------------------
BUILD_SH = REPO / "packaging" / "ci" / "macos-build.sh"
LINUX_SH = REPO / "packaging" / "ci" / "linux-build.sh"
needs_bash = pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None,
                                reason="sources the bash script")


def _script() -> str:
    return BUILD_SH.read_text(encoding="utf-8")


def _commands(text: str) -> list[str]:
    """Logical lines: backslash continuations joined, comments dropped."""
    joined = re.sub(r"\\\n\s*", " ", text)
    return [line.strip() for line in joined.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def _main_body() -> str:
    text = _script()
    return text[text.index("\nmain() {"):]


def _bash(snippet: str, timeout: float = 30, **env) -> subprocess.CompletedProcess:
    """Run `snippet` with the script's functions loaded (sourcing it must
    not start a build)."""
    return subprocess.run(
        ["bash", "-c", f'source "{BUILD_SH}"\nset +e\n{snippet}'],
        capture_output=True, text=True, timeout=timeout,
        env={**os.environ, "LT_KILL_GRACE": "0.2", **env})


@needs_bash
def test_the_build_script_is_executable_and_parses():
    assert BUILD_SH.stat().st_mode & 0o111
    subprocess.run(["bash", "-n", str(BUILD_SH)], check=True, timeout=30)


def test_the_build_script_keeps_the_pins_it_shares_with_the_other_platforms():
    text = _script()
    assert 'lock="packaging/build-lock-macos-$arch.txt"' in text
    for pin in ("packaging/labeling_tool.spec", "--python-version 3.12"):
        assert pin in text, pin
    # the lock decides the PyInstaller version; the script must not name another
    assert not re.search(r"pyinstaller==", text, re.I)


def test_the_minimum_macos_is_one_number_in_the_script_and_the_plist():
    spec = SPEC.read_text(encoding="utf-8")
    minimum = re.search(r'"LSMinimumSystemVersion": "([\d.]+)"', spec).group(1)
    assert f'MIN_MACOS="{minimum}"' in _script()
    from labeling_tool.update import checker
    assert minimum == f"{checker.MIN_MACOS}.0"
    assert '--platform "macosx_${MIN_MACOS/./_}_$arch"' in _script()
    assert '--max-macos "$MIN_MACOS" --arch "$arch"' in _script()


def test_packages_are_downloaded_capped_then_installed_from_that_folder_only():
    """pip prefers the newest wheel the build machine can run; installing
    from the capped download keeps the app able to start on MIN_MACOS."""
    commands = [c for c in _commands(_script()) if "-m pip " in c]
    downloads = [c for c in commands if "pip download" in c]
    installs = [c for c in commands if "pip install" in c]
    assert len(downloads) == 1 and len(installs) == 1
    assert "--no-deps" in downloads[0] and "--platform" in downloads[0] and '-r "$lock"' in downloads[0]
    for command in installs:
        assert '--no-index --find-links "$wheels"' in command, command
        assert "--no-deps" in command, command
    assert '-r "$lock"' in installs[0]
    body = _main_body()
    assert body.index("pip download") < body.index("check_wheelhouse ") < body.index("pip install")
    assert body.index("pip install") < body.index("-m pip check") < body.index("-m PyInstaller")


def test_build_info_is_written_before_signing_and_nothing_touches_the_app_after():
    body = _main_body()
    order = ['"$app/Contents/Resources/build-info.json" "$version" "$LT_COMMIT"',
             'codesign --force --deep -s - "$app"',
             'verify_signature "$app"',
             'run_selftest "$app"',
             'hdiutil attach -nobrowse -readonly',
             'verify_signature "$copy"',
             'run_selftest "$copy"',
             'launch_and_capture "$copy"',
             'shasum -a 256 "$dmg_name" > SHA256SUMS.txt']
    positions = [body.index(marker) for marker in order]
    assert positions == sorted(positions), list(zip(order, positions))
    assert "codesign --verify --deep --strict" in _script()
    # signed exactly once, and verified again after the app has been run
    assert body.count("codesign --force") == 1
    after_signing = body[body.index("codesign --force"):]
    assert after_signing.count('verify_signature "$app"') == 2
    for write in ('> "$app', '>> "$app', 'cp ', 'touch ', 'mv '):
        offenders = [c for c in _commands(after_signing) if write in c and "$app" in c.split(write, 1)[1]
                     and '"$diag' not in c.split(write, 1)[1]]
        assert not offenders, offenders


def test_the_dmg_holds_the_app_and_an_applications_link_under_the_clients_name():
    text = _script()
    assert "checker.full_asset_name(version, platform_id)" in text
    assert "checker.current_platform() != platform_id" in text
    assert 'ln -s /Applications "$stage/Applications"' in text
    assert 'ditto "$app" "$stage/$APP_NAME.app"' in text
    assert "hdiutil create" in text and "-format UDZO" in text
    assert '[ "$(readlink "$MOUNT_POINT/Applications")" = "/Applications" ]' in text
    assert 'APP_NAME="LM_LabelingTool"' in text
    # and the name the script asks for is the one the updater will look for
    from labeling_tool.update import checker
    assert checker.full_asset_name("dev-abc1234", "macos-arm64") == \
        "LM_LabelingTool-vdev-abc1234-macos14-arm64.dmg"


def test_every_wait_in_the_build_script_is_bounded():
    """macOS has no `timeout`; a hung pip, codesign or hdiutil would sit
    silent until the job's own limit."""
    commands = _commands(_script())
    for needle in ("-m pip download", "-m pip install", "-m pip check", "-m PyInstaller",
                   "-m venv", "codesign --force", "codesign --verify", "hdiutil create",
                   "hdiutil attach", 'hdiutil detach "$MOUNT_POINT"', "screencapture -x",
                   '--selftest=full'):
        hits = [c for c in commands if needle in c and not c.startswith("echo ")]
        assert hits, needle
        for command in hits:
            assert re.search(r"\bbounded \d+ ", command), command
    # background work is collected with a limit, never a bare `wait`
    for command in commands:
        if re.search(r"(^|[;&|]\s*)wait\b", command) and "wait_bounded" not in command:
            assert command.startswith('wait "$pid"'), command
    # (the suite is started and collected by two functions above main)
    for pid in ("$TESTS_PID", "$dmg_pid", "$audit_pid"):
        assert re.search(r"wait_bounded \d+ \"[^\"]+\" \"" + re.escape(pid) + '"', _script()), pid


def test_the_build_script_uses_nothing_macos_does_not_ship():
    """bash 3.2 and BSD userland: no GNU-only tools or bash 4 syntax."""
    code = "\n".join(_commands(_script()))
    for gnu in (r"\btimeout \d", r"\bsha256sum\b", r"readlink -f", r"-printf", r"sed -i",
                r"\bmapfile\b", r"\breadarray\b", r"declare -A", r"\$\{[A-Za-z_]+(,,|\^\^)\}",
                r"\bwait -n\b", r"xvfb-run", r"\bnproc\b"):
        assert not re.search(gnu, code), gnu


def test_tests_and_pyinstaller_run_side_by_side_and_failures_are_reported_late():
    script = _script()
    # one place starts the suite and one collects it, whichever half runs
    assert script.count("-m pytest tests labeling_tool/tests ") == 1
    assert script.count("TESTS_PID=$!") == 1 and script.count('wait_bounded 1800 "the test suite"') == 1
    assert "faulthandler_timeout=120" in script and "faulthandler_exit_on_timeout=true" in script
    # the default run (no argument): from the package half of main on
    body = _main_body()
    body = body[body.index("local dmg_name"):]
    start, collect = 'start_tests "$py"', 'collect_tests "$diag/pytest-$platform_id.log" tail'
    assert body.count(start) == 1 and body.count(collect) == 1
    assert body.index(start) < body.index("-m PyInstaller") < body.index(collect)
    assert body.index("dmg_pid=$!") < body.index("audit_pid=$!") < body.index('run_selftest "$app"')
    # the suite's result is read only after the dmg and its checksum exist
    assert body.index("SHA256SUMS.txt") < body.index(collect)
    tail = body[body.index('step "Summary"'):]
    assert 'if [ -n "$PROBLEMS" ]; then' in tail and "exit 1" in tail


def test_the_script_runs_either_half_on_request_and_both_by_default():
    """macos.yml runs the halves as two jobs; `bash macos-build.sh` alone
    is still the whole thing on a developer's Mac."""
    body = _main_body()
    assert 'MODE="all"' in _script().split("main() {")[0]
    assert '"") MODE="all" ;;' in body
    assert '--tests-only) MODE="tests" ;;' in body and '--skip-tests) MODE="package" ;;' in body
    # the tests-only half ends before anything is built
    tests_half = body[body.index('if [ "$MODE" = "tests" ]; then\n        step "Test suite"'):body.index("local dmg_name")]
    assert "return 0" in tests_half and "exit 1" in tests_half
    assert "PyInstaller" not in tests_half and "codesign" not in tests_half
    # and it installs exactly what the package half installs: same lines, before the split
    shared = body[:body.index('if [ "$MODE" = "tests" ]; then\n        step "Test suite"')]
    for line in ("-m pip download --no-deps", "check_wheelhouse", "-m pip install --no-index", "-m pip check"):
        assert line in shared, line


@needs_bash
def test_sourcing_the_script_starts_nothing():
    result = _bash("echo loaded")
    assert result.returncode == 0 and result.stdout == "loaded\n", result.stderr


@needs_bash
@pytest.mark.skipif(sys.platform == "darwin", reason="would start a real build on a Mac")
def test_off_macos_the_script_refuses_before_touching_anything():
    result = subprocess.run(["bash", str(BUILD_SH)], capture_output=True, text=True, timeout=30,
                            env={**os.environ, "LT_VERSION": "dev-test", "LT_COMMIT": "test"})
    assert result.returncode == 1 and "macOS only" in result.stderr
    missing = subprocess.run(["bash", str(BUILD_SH)], capture_output=True, text=True, timeout=30,
                             env={k: v for k, v in os.environ.items() if not k.startswith("LT_")})
    assert missing.returncode != 0 and "LT_VERSION" in missing.stderr


@needs_bash
def test_bounded_passes_through_the_commands_own_exit_code():
    result = _bash("bounded 20 'failing command' bash -c 'exit 37'; echo \"code=$?\"")
    assert "code=37" in result.stdout, result.stderr
    result = _bash("bounded 20 'working command' true; echo \"code=$?\"")
    assert "code=0" in result.stdout, result.stderr


@needs_bash
def test_bounded_stops_a_hung_command_and_its_children(tmp_path):
    marker = tmp_path / "child.pid"
    hung = f"bash -c 'sleep 300 & echo $! > {marker}; wait'"
    result = _bash(f'bounded 1 "a hung build" {hung}; echo "code=$?"', timeout=25)
    assert "code=124" in result.stdout, result.stderr
    assert "TIMEOUT: a hung build still running after 1s" in result.stderr
    child = int(marker.read_text())
    state = subprocess.run(["ps", "-o", "state=", "-p", str(child)], capture_output=True, text=True)
    assert state.stdout.strip() in ("", "Z"), "the hung command's child survived"


@needs_bash
def test_wait_bounded_collects_a_background_job_that_already_finished():
    result = _bash("bash -c 'exit 5' & pid=$!; sleep 0.5; wait_bounded 20 'job' \"$pid\"; echo \"code=$?\"")
    assert "code=5" in result.stdout, result.stderr


def _wheelhouse(tmp_path, names):
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    for name in names:
        (wheels / name).write_bytes(b"")
    lock = tmp_path / "lock.txt"
    return wheels, lock


@needs_bash
def test_the_wheelhouse_check_accepts_exactly_the_lock_as_macos_13_wheels(tmp_path):
    wheels, lock = _wheelhouse(tmp_path, [
        "numpy-1.26.4-cp312-cp312-macosx_11_0_arm64.whl",
        "opencv_python-4.11.0.86-cp37-abi3-macosx_13_0_arm64.whl",
        "requests-2.34.2-py3-none-any.whl"])
    lock.write_text("# comment\nnumpy==1.26.4\nopencv-python==4.11.0.86\nrequests==2.34.2\n",
                    encoding="utf-8")
    result = _bash(f'check_wheelhouse "{wheels}" "{lock}"; echo "code=$?"')
    assert "code=0" in result.stdout, result.stderr


@needs_bash
@pytest.mark.parametrize("extra, complaint", [
    ("scipy-1.17.1-cp312-cp312-macosx_15_0_arm64.whl", "built for macOS 15"),
    ("opencv-python-4.11.0.86.tar.gz", "fell back to the source"),
    ("notes.txt", "unexpected file"),
    ("six-1.17.0-py2.py3-none-any.whl", "the lock pins 1 packages, 2 files"),
])
def test_the_wheelhouse_check_refuses_what_would_break_the_package(tmp_path, extra, complaint):
    wheels, lock = _wheelhouse(tmp_path, ["numpy-1.26.4-cp312-cp312-macosx_11_0_arm64.whl", extra])
    lock.write_text("numpy==1.26.4\n", encoding="utf-8")
    result = _bash(f'check_wheelhouse "{wheels}" "{lock}"; echo "code=$?"')
    assert "code=1" in result.stdout, result.stdout + result.stderr
    assert complaint in result.stderr


@needs_bash
def test_problems_are_collected_not_fatal():
    result = _bash('note_problem "first thing"; note_problem "second thing"; printf "%s" "$PROBLEMS"')
    assert result.returncode == 0
    assert result.stdout == "first thing\nsecond thing\n"


# ---- .github/workflows/macos.yml ---------------------------------------------
MACOS_WF = REPO / ".github" / "workflows" / "macos.yml"
RELEASE_WF = REPO / ".github" / "workflows" / "release.yml"


def _workflow() -> dict:
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(MACOS_WF.read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as the boolean true
    data["on"] = data.pop(True) if True in data else data["on"]
    return data


def test_the_workflow_runs_by_hand_or_for_a_release_only():
    data = _workflow()
    assert set(data["on"]) == {"workflow_dispatch", "workflow_call"}
    # a second run on the same ref must not cancel a release's build
    assert "concurrency" not in data


def test_the_workflow_can_read_the_repository_and_nothing_more():
    """It builds packages. Publishing them is release.yml's job."""
    data = _workflow()
    assert data["permissions"] == {"contents": "read"}
    for job in data["jobs"].values():
        assert "permissions" not in job
    text = MACOS_WF.read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))
    for publishing in ("gh release", "softprops", "action-gh-release", "contents: write",
                       "GITHUB_TOKEN", "secrets.", "packages: write", "id-token"):
        assert publishing not in code, publishing


def test_the_matrix_builds_apple_silicon_only():
    job = _workflow()["jobs"]["build-macos"]
    matrix = job["strategy"]["matrix"]["include"]
    assert {(m["runner"], m["platform"]) for m in matrix} == {
        ("macos-15", "macos-arm64")}
    assert job["runs-on"] == "${{ matrix.runner }}"
    assert job["strategy"]["fail-fast"] is False
    from labeling_tool.update import checker
    for m in matrix:
        assert m["platform"] == checker.MAC_ARM
        assert (REPO / "packaging" / f"build-lock-{m['platform']}.txt").is_file()


def test_the_workflow_builds_with_the_script_and_a_tag_or_dev_version():
    job = _workflow()["jobs"]["build-macos"]
    steps = job["steps"]
    python = next(s for s in steps if s.get("uses", "").startswith("actions/setup-python@"))
    assert python["with"]["python-version"] == "3.12.10"
    assert python["with"]["cache-dependency-path"] == "packaging/build-lock-${{ matrix.platform }}.txt"
    version = next(s for s in steps if s.get("name") == "Version")["run"]
    assert 'version="dev-$short"' in version
    assert 'echo "LT_VERSION=$version" >> "$GITHUB_ENV"' in version
    assert 'short="${GITHUB_SHA:0:7}"' in version
    build = [s for s in steps if "macos-build.sh" in s.get("run", "")]
    # packaging only: the suite is the other job (test_the_suite_is_a_job_of_its_own)
    assert len(build) == 1 and build[0]["run"] == "bash packaging/ci/macos-build.sh --skip-tests"
    # a ceiling on the job and on the build step
    assert 0 < build[0]["timeout-minutes"] < job["timeout-minutes"] <= 120
    # QT_QPA_PLATFORM must not be set job-wide: the launch check needs a real window
    assert "QT_QPA_PLATFORM" not in MACOS_WF.read_text(encoding="utf-8")


@needs_bash
@pytest.mark.parametrize("ref_type, ref_name, given, expected", [
    ("tag", "v0.2.24", "", "v0.2.24"), ("branch", "main", "", "dev-abc1234"),
    ("tag", "v0.2.24-rc1", "", None),
    # a release candidate: the version typed into release.yml's manual run,
    # named as the tag's build will be
    ("branch", "main", "0.2.28", "v0.2.28"), ("tag", "v0.2.28", "0.2.28", "v0.2.28"),
    ("branch", "main", "v0.2.28", None), ("branch", "main", "0.2.28-rc1", None),
    ("branch", "main", "0.2.28;id", None), ("branch", "main", "0.2.28\n", None)])
def test_the_version_is_the_tags_or_a_dev_one(tmp_path, ref_type, ref_name, given, expected):
    step = next(s for s in _workflow()["jobs"]["build-macos"]["steps"] if s.get("name") == "Version")
    script = step["run"]
    # the input arrives through the environment, never pasted into the script
    assert step["env"] == {"LT_INPUT_VERSION": "${{ inputs.version }}"} and "${{" not in script
    out = tmp_path / "env"
    result = subprocess.run(["bash", "-e", "-c", script], capture_output=True, text=True, env={
        **os.environ, "GITHUB_REF_TYPE": ref_type, "GITHUB_REF_NAME": ref_name,
        "LT_INPUT_VERSION": given,
        "GITHUB_SHA": "abc1234def", "GITHUB_ENV": str(out)})
    if expected is None:
        assert result.returncode != 0 and not out.exists()
    else:
        assert out.read_text() == f"LT_VERSION={expected}\nLT_COMMIT=abc1234\n", result.stderr


def test_the_workflow_uploads_the_dmg_its_checksum_and_the_diagnostics():
    steps = _workflow()["jobs"]["build-macos"]["steps"]
    uploads = [s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@")]
    by_path = {s["with"]["path"]: s for s in uploads}
    assert set(by_path) == {"out/*", "diag/*"}
    dmg, diag = by_path["out/*"], by_path["diag/*"]
    assert dmg["with"]["name"] == "LM_LabelingTool-${{ matrix.platform }}-${{ env.LT_VERSION }}"
    assert dmg["with"]["compression-level"] == 0
    # both survive a failure the script only reports at the end
    assert "!cancelled()" in dmg["if"] and "env.LT_DMG_READY == '1'" in dmg["if"]
    assert 'echo "LT_DMG_READY=1" >> "$GITHUB_ENV"' in _script()
    assert "!cancelled()" in diag["if"]
    for upload in uploads:
        assert 0 < upload["with"]["retention-days"] <= 14
    # the script writes what these steps pick up
    script = _script()
    assert 'out="$REPO_ROOT/out" diag="$REPO_ROOT/diag"' in script
    assert '"$diag/sign-in-$platform_id.png"' in script


def test_the_suite_is_a_job_of_its_own():
    """A test that fails now and then must not cost a rebuild of the
    package: `gh run rerun --failed` re-runs the failed job only, so the
    suite and the package are two jobs, started together."""
    jobs = _workflow()["jobs"]
    assert set(jobs) == {"build-macos", "test-macos"}
    for job in jobs.values():
        assert "needs" not in job and "if" not in job     # side by side, both always
    tests = jobs["test-macos"]
    assert tests["strategy"] == jobs["build-macos"]["strategy"]
    assert tests["runs-on"] == "${{ matrix.runner }}"
    runs = [s["run"] for s in tests["steps"] if "run" in s]
    assert runs == ["bash packaging/ci/macos-build.sh --tests-only"]
    step = next(s for s in tests["steps"] if "run" in s)
    assert 0 < step["timeout-minutes"] < tests["timeout-minutes"] <= 60
    # the same interpreter and the same pip cache as the package job
    python = [next(s for s in job["steps"] if s.get("uses", "").startswith("actions/setup-python@"))["with"]
              for job in jobs.values()]
    assert python[0] == python[1]
    # its log is kept, under a name the release job does not publish
    upload = next(s for s in tests["steps"] if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert upload["with"]["path"] == "diag/*" and "!cancelled()" in upload["if"]
    assert not upload["with"]["name"].startswith("LM_LabelingTool-")
    assert upload["with"]["overwrite"] is True
    # and the package job no longer runs the suite
    package_runs = " ".join(s.get("run", "") for s in jobs["build-macos"]["steps"])
    assert "--tests-only" not in package_runs and "pytest" not in package_runs


def test_a_release_can_hand_the_workflow_its_version():
    call = _workflow()["on"]["workflow_call"]["inputs"]["version"]
    assert call["type"] == "string" and call["default"] == "" and call["required"] is False
    assert _workflow()["on"]["workflow_dispatch"] is None     # by hand: always a dev build


def test_the_workflow_uses_the_action_versions_the_release_does():
    release = RELEASE_WF.read_text(encoding="utf-8")
    for action in re.findall(r"uses: (\S+)", MACOS_WF.read_text(encoding="utf-8")):
        assert f"uses: {action}" in release, action


def test_the_windows_package_has_one_vc_runtime_only(monkeypatch, tmp_path):
    """PyQt5's copies from 2019 sit in its own folder and, loaded first (the
    entry script and PyInstaller's Qt hook both import PyQt5 early), broke
    onnxruntime: the current files take their place."""
    import sys
    for name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll"):
        (tmp_path / name).touch()
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    qt = r"PyQt5\Qt5\bin" + "\\"
    found = [(qt + "MSVCP140.dll", "old", "BINARY"), (qt + "Qt5Core.dll", "qt", "BINARY"),
             (qt + "VCRUNTIME140_1.dll", "old", "BINARY"), ("python312.dll", "py", "BINARY")]
    calls = _run_spec(monkeypatch, "win32", binaries=found)
    assert calls["COLLECT"][0][1] == [
        (qt + "MSVCP140.dll", str(tmp_path / "msvcp140.dll"), "BINARY"), found[1],
        (qt + "VCRUNTIME140_1.dll", str(tmp_path / "vcruntime140_1.dll"), "BINARY"), found[3]]
