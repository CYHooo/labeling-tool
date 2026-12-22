"""Export a SAM2.1 small checkpoint to the ONNX files the app ships.

Run on a machine with torch and sam2 (see tools/requirements-export.txt):

    python -m tools.export_sam2_onnx generic sam2.1_hiera_small.pt
    python -m tools.export_sam2_onnx crack   sam2.1_hiera_small_crack.pt

Writes sam2.1_small_<kind>_encoder.int8.onnx and _decoder.onnx into
labeling_tool/models/sam/. Three things matter for the result:

* the encoder's MatMuls are quantized to INT8 with reduce_range, because full
  8-bit weights can saturate on CPUs without VNNI;
* constants are folded ahead of time (loading takes 0.3 s instead of 2.7 s);
  fold with the onnxruntime version the app is packaged with;
* "crack" returns one mask, "generic" three candidates.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import onnxruntime as ort
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from sam2.build_sam import build_sam2

_CONFIG = "configs/sam2.1/sam2.1_hiera_s.yaml"
_OUT_DIR = Path(__file__).resolve().parent.parent / "labeling_tool" / "models" / "sam"
_FEATURES = ["image_embeddings", "high_res_feats_0", "high_res_feats_1"]


class _Encoder(torch.nn.Module):
    def __init__(self, sam):
        super().__init__()
        self.sam = sam

    def forward(self, images):
        out = self.sam.forward_image(images)
        _, feats, _, sizes = self.sam._prepare_backbone_features(out)
        feats[-1] = feats[-1] + self.sam.no_mem_embed
        hr0, hr1, emb = (f.permute(1, 2, 0).reshape(images.shape[0], -1, *size)
                         for f, size in zip(feats, sizes))
        return emb, hr0, hr1


class _Decoder(torch.nn.Module):
    def __init__(self, sam, multimask: bool):
        super().__init__()
        self.sam = sam
        self.multimask = multimask

    def forward(self, emb, hr0, hr1, point_coords, point_labels):
        sparse, dense = self.sam.sam_prompt_encoder(
            points=(point_coords, point_labels), boxes=None, masks=None)
        masks, iou, _, _ = self.sam.sam_mask_decoder(
            image_embeddings=emb, image_pe=self.sam.sam_prompt_encoder.get_dense_pe(),
            sparse_prompt_embeddings=sparse, dense_prompt_embeddings=dense,
            multimask_output=self.multimask, repeat_image=False,
            high_res_features=[hr0, hr1])
        return masks, iou


def _fold_constants(src: Path, dst: Path) -> None:
    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    options.optimized_model_filepath = str(dst)
    ort.InferenceSession(str(src), options, providers=["CPUExecutionProvider"])


@torch.no_grad()
def export(kind: str, checkpoint: Path, out_dir: Path = _OUT_DIR) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    sam = build_sam2(_CONFIG, str(checkpoint), device="cpu").eval()
    image = torch.randn(1, 3, 1024, 1024)
    encoder, decoder = _Encoder(sam), _Decoder(sam, multimask=kind == "generic")
    points = torch.tensor([[[500.0, 510.0], [300.0, 200.0]]])
    labels = torch.tensor([[1, 0]], dtype=torch.int32)
    with tempfile.TemporaryDirectory() as tmp:
        full, small = Path(tmp) / "full.onnx", Path(tmp) / "int8.onnx"
        torch.onnx.export(encoder, image, full, opset_version=17, dynamo=False,
                          input_names=["images"], output_names=_FEATURES)
        quantize_dynamic(str(full), str(small), op_types_to_quantize=["MatMul", "Gemm"],
                         per_channel=True, reduce_range=True, weight_type=QuantType.QInt8)
        _fold_constants(small, out_dir / f"sam2.1_small_{kind}_encoder.int8.onnx")
    torch.onnx.export(
        decoder, (*encoder(image), points, labels),
        out_dir / f"sam2.1_small_{kind}_decoder.onnx", opset_version=17, dynamo=False,
        input_names=[*_FEATURES, "point_coords", "point_labels"],
        output_names=["low_res_masks", "iou_predictions"],
        dynamic_axes={"point_coords": {1: "num_points"}, "point_labels": {1: "num_points"}})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind", choices=("crack", "generic"))
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--out", type=Path, default=_OUT_DIR)
    args = parser.parse_args()
    export(args.kind, args.checkpoint, args.out)
