import numpy as np

from labeling_tool.core.sam.predictor import select_mask


def test_select_mask_picks_highest_iou_and_thresholds():
    # 3 candidate masks (logits), iou says mask #1 is best
    masks = np.stack([
        np.full((4, 4), -5.0),
        np.where(np.eye(4) > 0, 3.0, -3.0),      # diagonal positive
        np.full((4, 4), -1.0),
    ])[None]                                       # (1,3,4,4)
    iou = np.array([[0.1, 0.9, 0.2]], np.float32)
    out = select_mask(masks, iou)
    assert out.dtype == np.uint8
    assert set(np.unique(out)).issubset({0, 255})
    assert out[0, 0] == 255 and out[0, 1] == 0    # diagonal mask chosen


def test_select_mask_rejects_whole_image_blowup():
    H = W = 10
    big = np.full((H, W), 5.0)                       # whole image (area 1.0)
    small = np.full((H, W), -5.0); small[2:5, 2:5] = 5.0   # 9 px
    masks = np.stack([big, small])[None]             # (1,2,H,W)
    iou = np.array([[0.99, 0.40]], np.float32)       # blow-up has higher iou
    out = select_mask(masks, iou)
    assert int((out > 0).sum()) == 9                 # tight region kept, not whole image
    assert out[3, 3] == 255 and out[0, 0] == 0


def test_select_mask_all_blowups_picks_smallest():
    H = W = 10
    a = np.full((H, W), 5.0)                          # area 1.0
    b = np.full((H, W), -5.0); b[0:9, :] = 5.0        # area 0.9
    masks = np.stack([a, b])[None]
    iou = np.array([[0.9, 0.5]], np.float32)          # both > 0.85 -> smallest wins
    out = select_mask(masks, iou)
    assert abs(float((out > 0).mean()) - 0.9) < 1e-6
