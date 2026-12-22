# SAM2.1 small ONNX 모델

SAM 분할용 모델입니다. git 으로 함께 배포되며, torch 와 GPU 없이 onnxruntime(CPU)만으로 동작합니다.

| 파일 | 용도 |
|---|---|
| `sam2.1_small_crack_encoder.int8.onnx`, `sam2.1_small_crack_decoder.onnx` | **균열** 전용 (균열 데이터로 미세 조정) |
| `sam2.1_small_generic_encoder.int8.onnx`, `sam2.1_small_generic_decoder.onnx` | 박리와 사용자 카테고리 (원본 모델) |

인코더는 INT8 로 양자화되어 있습니다. 전처리 규칙은 `labeling_tool/core/sam/sam2_predictor.py` 를 참고하세요.

## 다시 만들기 (torch 가 있는 머신에서 1회)

```bash
pip install -r tools/requirements-export.txt      # sam2 는 파일 안의 안내대로 설치
python -m tools.export_sam2_onnx crack   <균열 체크포인트.pt>
python -m tools.export_sam2_onnx generic sam2.1_hiera_small.pt
```
