"""Build smoke test entry point used by CI on the packaged exe."""
from labeling_tool import selftest
from labeling_tool.core import app_paths


def test_full_reports_missing_module(monkeypatch, tmp_path):
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    monkeypatch.setattr(selftest, "COMMON_MODULES", ())
    monkeypatch.setattr(selftest, "_check_onnx", lambda: None)
    monkeypatch.setattr(selftest, "_check_login_dialog", lambda: None)
    monkeypatch.setattr(selftest, "FULL_MODULES", ("definitely_missing_mod_xyz",))
    monkeypatch.setattr(selftest, "_check_sam2_cfg", lambda: None)
    monkeypatch.setattr(selftest, "_check_backend", lambda: None)
    monkeypatch.setattr(selftest, "_check_fewshot_available", lambda: None)
    assert selftest.run_selftest("full") == 1
    log = (tmp_path / "selftest.log").read_text(encoding="utf-8")
    assert "FAIL import definitely_missing_mod_xyz" in log
    assert "RESULT: FAIL" in log


def test_full_checks_fewshot_available(monkeypatch, tmp_path):
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    monkeypatch.setattr(selftest, "COMMON_MODULES", ())
    monkeypatch.setattr(selftest, "FULL_MODULES", ())
    monkeypatch.setattr(selftest, "_check_onnx", lambda: None)
    monkeypatch.setattr(selftest, "_check_login_dialog", lambda: None)
    monkeypatch.setattr(selftest, "_check_sam2_cfg", lambda: None)
    monkeypatch.setattr(selftest, "_check_backend", lambda: None)
    monkeypatch.setattr("labeling_tool.ui.login_dialog.fewshot_available", lambda: False)
    assert selftest.run_selftest("full") == 1
    log = (tmp_path / "selftest.log").read_text(encoding="utf-8")
    assert "FAIL few-shot stack available" in log


def test_full_checks_have_no_sam3():
    names = [name for name, _ in selftest._checks("full")]
    assert not any("sam3" in n for n in names)
    assert "SAM2 hydra config composes" in names
    assert "exe backend is sam2" in names


def test_unknown_variant(monkeypatch, tmp_path):
    """lite is gone as of v1.3.0, so it is now an unknown variant too."""
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    # each run rewrites selftest.log, so check the log of the last one
    assert selftest.run_selftest("lite") == 2
    assert selftest.run_selftest("medium") == 2
    log = (tmp_path / "selftest.log").read_text(encoding="utf-8")
    assert "unknown selftest variant: 'medium'" in log


def test_default_home_on_linux_frozen_writes_log_under_xdg(monkeypatch, tmp_path):
    """No user_data_home() override: the default must resolve through the
    real function, which on a Linux frozen build is the XDG data dir, not
    app_home()'s /opt/lm-labeling-tool (root-owned, read-only)."""
    monkeypatch.setattr(app_paths.sys, "frozen", True, raising=False)
    monkeypatch.setattr(app_paths.sys, "executable",
                         str(tmp_path / "opt" / "lm-labeling-tool" / "LM_LabelingTool"))
    monkeypatch.setattr(app_paths.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    # This test is only about where the log lands, not about the checks
    # themselves, so replace them with an empty set rather than running the
    # full torch/SAM/Qt import suite.
    monkeypatch.setattr(selftest, "_checks", lambda variant: iter(()))

    assert selftest.run_selftest("full") == 0

    log_path = tmp_path / "xdg" / "lm-labeling-tool" / "selftest.log"
    assert log_path.exists()
    assert "RESULT: PASS" in log_path.read_text(encoding="utf-8")


def test_app_main_dispatches_selftest(monkeypatch):
    from labeling_tool import app
    monkeypatch.setattr(selftest, "run_selftest", lambda variant: {"full": 7}.get(variant, 3))
    assert app.main(["--selftest=full"]) == 7
    assert app.main(["--selftest"]) == 7          # bare flag -> full, the only variant


def test_log_names_the_check_in_progress(monkeypatch, tmp_path):
    """A check that hangs never returns, so the end-of-run report is never
    written. The log must already name the running check while it runs --
    CI run 36856399327 hung 23 minutes leaving no trace of which one."""
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    seen = []

    def _peek():
        seen.append((tmp_path / "selftest.log").read_text(encoding="utf-8"))

    monkeypatch.setattr(selftest, "_checks", lambda variant: iter([("peeks at the log", _peek)]))
    assert selftest.run_selftest("full") == 0
    assert "RUN  peeks at the log" in seen[0]


def test_a_hung_run_dumps_every_thread_and_exits(monkeypatch, tmp_path):
    """faulthandler is armed for the whole run, so a hang ends with every
    thread's traceback in selftest-hang.txt instead of running into the CI
    job's six-hour limit; a run that finishes disarms it."""
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    monkeypatch.setattr(selftest, "_checks", lambda variant: iter(()))
    calls = []
    monkeypatch.setattr(selftest.faulthandler, "dump_traceback_later",
                        lambda timeout, **kw: calls.append(("arm", timeout, kw)))
    monkeypatch.setattr(selftest.faulthandler, "cancel_dump_traceback_later",
                        lambda: calls.append(("disarm",)))
    assert selftest.run_selftest("full") == 0
    (arm, timeout, kw), (disarm,) = calls
    assert arm == "arm" and disarm == "disarm"
    assert timeout == selftest.HANG_SECONDS
    assert kw["exit"] is True
    assert kw["file"].name == str(tmp_path / "selftest-hang.txt")


def test_a_finished_run_leaves_no_hang_file(monkeypatch, tmp_path):
    """On Windows user_data_home() is the exe's own directory, so CI's
    selftest of dist/ writes into the bundle that gets layered. An empty
    selftest-hang.txt left behind there joined the runtime layer and moved
    the runtime id (r88c8d3f0 -> r2853893c), which would have pushed every
    Windows user onto a full reinstall. Only a hang may leave it."""
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    monkeypatch.setattr(selftest, "_checks", lambda variant: iter([("ok", lambda: None)]))
    assert selftest.run_selftest("full") == 0
    assert not (tmp_path / "selftest-hang.txt").exists()


# ---- production: the Intel Mac package, built without the few-shot stack ----

def test_production_runs_the_common_checks_only():
    full = [name for name, _ in selftest._checks("full")]
    production = [name for name, _ in selftest._checks("production")]
    for mod in selftest.COMMON_MODULES:
        assert f"import {mod}" in production
    for name in ("MobileSAM ONNX models", "Qt login dialog (offscreen)", "SVG icons render"):
        assert name in production
    for mod in selftest.FULL_MODULES:
        assert f"import {mod}" not in production
    for name in ("SAM2 hydra config composes", "exe backend is sam2", "few-shot stack available"):
        assert name in full and name not in production
    assert "few-shot reported unavailable" in production
    assert "few-shot reported unavailable" not in full


def test_full_check_list_is_unchanged():
    """`full` is what the Windows and Linux releases run: pinned name by name."""
    assert [name for name, _ in selftest._checks("full")] == (
        [f"import {mod}" for mod in selftest.COMMON_MODULES]
        + ["MobileSAM ONNX models", "Qt login dialog (offscreen)", "SVG icons render"]
        + [f"import {mod}" for mod in selftest.FULL_MODULES]
        + ["SAM2 hydra config composes", "exe backend is sam2", "few-shot stack available"])


def _stub_common(monkeypatch, tmp_path):
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    monkeypatch.setattr(selftest, "COMMON_MODULES", ())
    monkeypatch.setattr(selftest, "_check_onnx", lambda: None)
    monkeypatch.setattr(selftest, "_check_login_dialog", lambda: None)
    monkeypatch.setattr(selftest, "_check_svg_icons", lambda: None)


def test_production_passes_when_fewshot_is_reported_unavailable(monkeypatch, tmp_path):
    _stub_common(monkeypatch, tmp_path)
    monkeypatch.setattr("labeling_tool.ui.login_dialog.fewshot_available", lambda: False)
    assert selftest.run_selftest("production") == 0
    log = (tmp_path / "selftest.log").read_text(encoding="utf-8")
    assert "selftest variant=production" in log
    assert "OK   few-shot reported unavailable" in log
    assert "RESULT: PASS" in log


def test_production_fails_when_the_fewshot_stack_was_bundled(monkeypatch, tmp_path):
    """torch in a production bundle means the spec's excludes stopped
    working: the package is hundreds of MB larger and offers a tool whose
    other half (sam2, annotation_tool) is not there."""
    _stub_common(monkeypatch, tmp_path)
    monkeypatch.setattr("labeling_tool.ui.login_dialog.fewshot_available", lambda: True)
    assert selftest.run_selftest("production") == 1
    log = (tmp_path / "selftest.log").read_text(encoding="utf-8")
    assert "FAIL few-shot reported unavailable" in log


def test_unknown_variant_names_the_known_ones(monkeypatch, tmp_path):
    monkeypatch.setattr(selftest, "user_data_home", lambda: tmp_path)
    assert selftest.run_selftest("medium") == 2
    log = (tmp_path / "selftest.log").read_text(encoding="utf-8")
    assert "full" in log and "production" in log


def test_selftest_variants_match_the_build_variants():
    from labeling_tool.update.version import VARIANTS
    assert set(selftest.SELFTEST_VARIANTS) == set(VARIANTS)


def test_app_main_dispatches_the_production_selftest(monkeypatch):
    from labeling_tool import app
    monkeypatch.setattr(selftest, "run_selftest", lambda variant: {"production": 5}.get(variant, 3))
    assert app.main(["--selftest=production"]) == 5
