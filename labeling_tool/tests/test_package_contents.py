"""What the packaged app is built from: no GPU stack, four SAM models."""
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "packaging"))
import deb  # noqa: E402
import layers  # noqa: E402
import lock_parity  # noqa: E402

GPU_STACK = re.compile(r"^(torch|torchvision|triton|sam-?2|hydra-core|omegaconf|"
                       r"iopath|nvidia-.*)$")


@pytest.mark.parametrize("name", ["build-lock.txt", "build-lock-linux.txt"])
def test_locks_carry_no_gpu_stack(name):
    lock = lock_parity.parse_lock((REPO / "packaging" / name).read_text(encoding="utf-8"))
    assert not [p for p in lock if GPU_STACK.match(p)]
    assert lock["onnxruntime"] == "1.32.0" and lock["numpy"] == "1.26.4"


def test_parity_rules_name_no_gpu_package():
    assert not [p for p in lock_parity.PLATFORM_ONLY if GPU_STACK.match(p)]


def test_the_spec_bundles_the_models_and_no_gpu_stack():
    spec = (REPO / "packaging" / "labeling_tool.spec").read_text(encoding="utf-8")
    assert not re.search(r"torch|sam2\b|hydra|omegaconf|nvidia|annotation_tool", spec)
    assert '"models", "sam", "*.onnx"' in spec
    models = sorted(p.name for p in (REPO / "labeling_tool/models/sam").glob("*.onnx"))
    assert models == ["sam2.1_small_crack_decoder.onnx",
                      "sam2.1_small_crack_encoder.gpu.onnx",
                      "sam2.1_small_crack_encoder.int8.onnx",
                      "sam2.1_small_generic_decoder.onnx",
                      "sam2.1_small_generic_encoder.gpu.onnx",
                      "sam2.1_small_generic_encoder.int8.onnx"]


@pytest.mark.parametrize("rel", [
    ".github/workflows/release.yml", ".github/workflows/builder.yml",
    "packaging/ci/linux-build.sh", "packaging/ci/local-build.sh",
    "packaging/ci/local-build.ps1"])
def test_builds_install_and_test_no_gpu_stack(rel):
    text = (REPO / rel).read_text(encoding="utf-8")
    assert not re.search(r"torch|sam2|SAM2_BUILD|annotation_tool", text, re.IGNORECASE)


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_app_layer_is_the_labeling_tool_only(platform):
    assert [p for p in layers.app_layer_prefixes(platform) if p.endswith("/")] \
        == ["_internal/labeling_tool/"]


def test_a_full_deb_install_still_clears_the_old_annotation_tool():
    # Updating from a version that had it, zip updates may have left files
    # there that dpkg never recorded.
    assert "/opt/lm-labeling-tool/_internal/annotation_tool" in deb.PREINST
