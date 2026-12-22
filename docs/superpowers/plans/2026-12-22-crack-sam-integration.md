# SAM2.1 点选标注与移除 Few-shot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** SAM 页能点选或描线标注裂缝，其他类别改用通用版 SAM2.1，并删除 Few-shot 页及 torch 依赖。

**Architecture:** 一个 ONNX predictor 类服务两个模型（裂缝版窗口 512、通用版 1024），画布按当前类别选用；描线是独立的纯函数，结果并入现有的 SAM 预览，因此确认、撤销、自动保存沿用现有路径。Few-shot 先从程序中移除，再从打包中移除 torch。

**Tech Stack:** Python 3.12, PyQt5, onnxruntime 1.17.3 (CPU), OpenCV, scikit-image, pytest（offscreen Qt）。

**Spec:** `docs/superpowers/specs/2026-12-22-crack-sam-integration-design.md`

## Global Constraints

- 在新分支 `feat/crack-sam` 上工作；动代码前先打本地标签 `fewshot-last`。**不推送、不发布**，推送由用户决定。
- 测试命令（下称 `TEST`）：`QT_QPA_PLATFORM=offscreen python -m pytest tests labeling_tool/tests -q -p no:cacheprovider`；装了 `pytest-xdist` 可加 `-n 24`（约 8 秒）。用 Python 3.12 和 `packaging/build-lock-linux.txt` 中的版本。
- 基线（2026-12-22）：1296 passed，2 failed。这 2 个在改动前就失败，不属于本计划，也不能增加：
  `test_launch_scripts.py::test_sh_launcher_runs_from_another_directory`、
  `test_side_panel.py::test_the_list_column_fits_its_narrowest_width_in_every_language`。
- Task 1～4 期间另跑 `annotation_tool/tests`（无 torch 的环境可跳过需要 torch 的部分）；Task 5 起该目录不存在。
- 归一化：均值 `[123.675, 116.28, 103.53]`，标准差 `[58.395, 57.12, 57.375]`；`point_labels` 为 int32；不加填充点。
- 裁剪窗口：裂缝 512，通用 1024。
- 运行时不得 import torch、sam2、onnx。
- 界面文字必须有韩 / 中 / 英三份（`tests/test_i18n_coverage.py` 会检查）；代码注释和提交信息用英文，与仓库现状一致。

## Review Focus

1. 照片（或贴边裁剪块）小于 512，或不是正方形 → 预览与原图对齐、尺寸一致（Task 1）。
2. 有未确认选区时，用数字键在裂缝与剥落之间切换 → 选区写入**原**类别，不丢失、不写错层（Task 4）。
3. 描线时两次点在同一位置，或点在照片边缘 → 不崩溃，不画出多余的线（Task 2、3）。
4. 撤销跨越「点选 → 描线」边界，再重做 → 预览和方式按钮都回到对应状态（Task 3、4）。
5. 模型文件缺失或损坏 → 程序照常打开，SAM 不可用或提示失败，画笔不受影响（Task 1、4）。

---

### Task 1: SAM2.1 predictor 与模型文件

**Files:**
- Create: `labeling_tool/core/sam/sam2_predictor.py`
- Create: `labeling_tool/models/sam/` 下四个 `.onnx`，从 `/home/claire/NAS/LASTMILE/checkPoints/SAM2.1_CrackTuning/labeling_tool_int8/` 复制
- Test: `labeling_tool/tests/test_sam2_predictor.py`

**Interfaces:**
- Consumes: `core.sam.predictor.select_mask(masks, iou)`、`core.app_paths.bundled_path`
- Produces:
  - `class Sam2OnnxPredictor(encoder, decoder, crop_px: int)`，属性 `crop_px`；`set_image(bgr) -> None`；`predict(points_xy, labels) -> np.ndarray`（uint8 0/255，尺寸同输入）
  - `class LazySam2Predictor(kind: str)`，`kind` 为 `"crack"` 或 `"generic"`，接口相同；第一次 `set_image` 时才创建 session；加载失败时抛出原异常
  - `model_paths(kind) -> tuple[Path, Path]`；`models_available() -> bool`（四个文件都存在）
  - `CROP_PX = {"crack": 512, "generic": 1024}`

- [ ] **Step 1: 建分支、打标签、复制模型并核对 SHA-256**

  `git switch -c feat/crack-sam && git tag fewshot-last`。先提交本设计文档和计划。预期校验值：

  ```
  77f948f83ebb3ff90b25c3beb97576566a1b2fff02fb85d1e97a9783d7d6d29f  sam2.1_small_crack_decoder.onnx
  35ae33bd9915eddad81b923d02b0d7bef598023e63f5fdbfdb50fb46964879a0  sam2.1_small_crack_encoder.int8.onnx
  1a69242980922ee6cc3fd6ade0224ffd17ae7eda79f46bf1b961ddc36416fe0e  sam2.1_small_generic_decoder.onnx
  80bf7987dcc2b58a436066b53dde527308d1c38d225ec2d0ddb37985fcdbc0a8  sam2.1_small_generic_encoder.int8.onnx
  ```

- [ ] **Step 2: 写失败测试**（假 session：记录输入，返回固定输出）

  ```python
  def test_encoder_input_is_padded_square_and_normalized():
      p, enc, _ = make(crop_px=512)
      p.set_image(np.full((256, 512, 3), 255, np.uint8))
      x = enc.last["images"]
      assert x.shape == (1, 3, 1024, 1024) and x.dtype == np.float32
      assert np.allclose(x[0, :, 0, 0], (255 - MEAN) / STD, atol=1e-4)   # RGB order
      assert (x[0, :, 600:, :] == 0).all()                               # padding stays 0

  def test_points_scale_to_1024_as_int32_labels_without_padding_point():
      p, _, dec = make(crop_px=512)
      p.set_image(np.zeros((512, 512, 3), np.uint8)); p.predict([(100, 50)], [1])
      assert dec.last["point_coords"].tolist() == [[[200.0, 100.0]]]
      assert dec.last["point_labels"].dtype == np.int32 and dec.last["point_labels"].shape == (1, 1)

  def test_output_matches_a_non_square_crop():
      # decoder logits: +1 in the left half of the 256 grid, -1 elsewhere
      p, *_ = make(crop_px=512, logits=left_half())
      p.set_image(np.zeros((300, 500, 3), np.uint8)); m = p.predict([(5, 5)], [1])
      assert m.shape == (300, 500) and set(np.unique(m)) == {0, 255}
      assert m[:, :240].all() and not m[:, 260:].any()

  def test_three_candidates_drop_a_whole_image_blowup():    # generic decoder
      # candidate 0 covers everything with iou .99, candidate 1 a block with .8
      assert 0 < (predict_generic() > 0).mean() < 0.5

  def test_predict_before_set_image_raises():               # RuntimeError
  def test_lazy_predictor_opens_no_session_until_set_image(monkeypatch):
  def test_lazy_predictor_raises_when_a_file_is_corrupt(tmp_path, monkeypatch):
  def test_models_available_needs_all_four_files(tmp_path, monkeypatch):
  def test_bundled_models_run_end_to_end():
      # real files, both kinds: a 5 px dark line on grey, one click on it
      # -> crack mask overlaps the line, covers < 5 % of the crop
      # generic: a dark 200x200 square, one click -> IoU with the square > .8
  ```

- [ ] **Step 3: 运行，确认因模块不存在而失败**
- [ ] **Step 4: 实现。** 按 spec §5 的五个步骤。`SessionOptions.enable_cpu_mem_arena = False`，只用 `CPUExecutionProvider`。
  mask 先放大到边长并去掉补边，再交给 `select_mask`。onnxruntime 在函数内 import。
- [ ] **Step 5: 运行 `TEST`，新测试通过，其余与基线一致**
- [ ] **Step 6: 提交** `feat(sam): SAM2.1 small ONNX predictor with crack and generic models`

---

### Task 2: 两点描线

**Files:**
- Create: `labeling_tool/core/sam/crack_trace.py`
- Test: `labeling_tool/tests/test_crack_trace.py`

**Interfaces:**
- Produces: `trace(bgr, p0: tuple[int, int], p1: tuple[int, int]) -> np.ndarray`（形状 (N, 2) 的整数 (x, y)，原图坐标，首尾为两个输入点）；`class TraceTooFar(ValueError)`；`MAX_SPAN_PX = 1024`

- [ ] **Step 1: 写失败测试**

  ```python
  def test_follows_a_curved_dark_line():
      # 800x800 grey image, 4 px dark sine curve; click both ends
      pts = trace(img, start, end)
      assert distance_to_curve(pts).max() <= 4            # a straight line would miss by > 40
  def test_ends_are_the_clicked_points():
  def test_path_is_8_connected():
      assert np.abs(np.diff(pts, axis=0)).max() == 1
  def test_same_point_twice_gives_one_point():
  def test_points_on_the_photo_border_stay_inside():      # (0, 0) and (w-1, h-1) of a 300x200 photo
  def test_too_far_raises():                              # dx = 1025 -> TraceTooFar; dx = 1024 works
  def test_a_flat_image_does_not_divide_by_zero():        # constant grey -> still returns a path
  ```

- [ ] **Step 2: 运行，确认失败**
- [ ] **Step 3: 实现。** 参数见 spec §5「描线」。用 `skimage.filters.sato(black_ridges=True)` 和
  `skimage.graph.route_through_array(fully_connected=True, geometric=True)`；除以分位数时加 `1e-6`。两个 skimage 子模块写成模块顶部的显式 import，便于 PyInstaller 收集。
- [ ] **Step 4: 运行 `TEST`，通过**
- [ ] **Step 5: 提交** `feat(sam): trace a crack between two clicks`

---

### Task 3: 画布支持裂缝点选与描线

**Files:**
- Modify: `labeling_tool/core/canvas/image_canvas.py:113-128, 333-505, 592-600, 645-655, 769-776`
- Test: `labeling_tool/tests/test_sam_canvas.py`、`labeling_tool/tests/test_canvas_classes.py`

**Interfaces:**
- Consumes: Task 1 的 predictor 接口、Task 2 的 `trace` 和 `TraceTooFar`
- Produces（`ImageCanvas`）：
  - `set_sam_predictor(predictor, crack=None)`：`predictor` 用于面状类别；`crack=None` 时裂缝也用 `predictor`（现有测试依赖单参数形式）
  - `set_sam_trace(enabled: bool)`、属性 `sam_trace: bool`
  - `leave_sam_class(new_cid: int) -> bool`：新类别使用另一个 predictor 时，先把未确认选区写入当前类别并清空 SAM 状态；有写入则返回 True。**不**修改 `current_class_id`
  - 信号 `sam_notice = pyqtSignal(str)`，参数为文字 key：`"sam_trace_too_far"` 或 `"sam_failed"`

- [ ] **Step 1: 写失败测试**

  ```python
  def test_crack_commit_writes_only_the_crack_layer():
      # spalling already covers the block; commit with class 1
      assert c.layers[1][15, 15] == 255 and (c.layers[2] == spalling_before).all()
  def test_crack_commit_keeps_the_mask_width():            # the 10x20 block stays 200 px, not thinned
  def test_crack_uses_its_own_predictor_and_crop():        # 1500x1500 photo: crop 512 for class 1, 1024 for class 2
  def test_leaving_crack_commits_into_crack_first():
      assert c.leave_sam_class(2) and c.layers[1].any() and not c.layers[2].any()
  def test_switching_between_area_classes_keeps_the_preview():
      assert not c.leave_sam_class(3) and c.has_sam_preview()
  def test_the_new_predictor_encodes_again_after_a_class_change():
  def test_trace_draws_a_one_px_line_between_clicks():     # monkeypatch trace(); 3 clicks -> 2 segments
  def test_first_trace_click_has_no_preview_but_can_be_undone():
  def test_trace_ignores_the_right_button():
  def test_trace_keeps_the_point_selection_preview():      # point-select, switch to trace, both committed together
  def test_undo_and_redo_cross_the_method_boundary():      # sam_trace flag and preview are both restored
  def test_too_far_adds_no_point_and_reports():            # sam_notice == "sam_trace_too_far"
  def test_a_commit_is_one_undo_step():
  def test_a_failed_predictor_reports_and_keeps_earlier_regions():   # sam_notice == "sam_failed"
  ```

  把 `test_canvas_classes.py::test_sam_never_writes_crack` 改为 `test_sam_writes_the_crack_line_when_it_is_current`：裂缝层有写入，剥落层为空。

- [ ] **Step 2: 运行，确认失败**
- [ ] **Step 3: 实现。** 决定如下：
  - 裁剪边长取当前 predictor 的 `crop_px`，没有该属性时用 `SAM_CROP_PX`。
  - 描线结果画入 `_sam_accum` 的**副本**（撤销记录持有旧数组，不能原地改）。
  - `_sam_step_state` 增加描线点列和 `sam_trace`；两种方式共用一套撤销记录。
  - 切到描线时先调用 `_finalize_current_region()`；切回点选时清空描线点列，保留预览。
  - 描线点沿用 `_paint_sam_points` 的绿色圆点；只有一个点、还没有预览时也要画出来。
  - `_sam_encode_crop` 期间显示等待光标，用 `try/finally` 恢复。
  - `commit_sam` 直接写入当前类别，删除「裂缝改写剥落」的分支；`_clear_other_areas` 对裂缝本来就不起作用。
- [ ] **Step 4: 运行 `TEST`，通过；`test_sam_canvas.py` 原有测试不改即通过**
- [ ] **Step 5: 提交** `feat(canvas): SAM point selection and tracing for cracks`

---

### Task 4: 窗口与文字，移除 MobileSAM

**Files:**
- Modify: `labeling_tool/core/window/ui_builder.py:761-783`；`labeling_tool/core/window/main_window.py:74-80, 138-184, 582-629, 780-801`；`labeling_tool/ui/main_window.py:311-325`
- Modify: `labeling_tool/core/i18n/strings_{ko,zh,en}.py`、`docs/i18n-glossary.md`、`labeling_tool/selftest.py`
- Modify: `labeling_tool/core/sam/predictor.py`：只保留 `crop_window`、`SAM_CROP_PX`、`SAM_MAX_AREA_FRAC`、`select_mask`
- Delete: `mobile_sam_encoder.onnx`、`mobile_sam_decoder.onnx`、`tools/export_mobilesam_onnx.py`
- Create: `tools/export_sam2_onnx.py`，由 `checkPoints/SAM2.1_CrackTuning/scripts/` 的 `export.py`、`export_gen.py`、`quant7.py`、`fold.py` 合并而成
- Test: `test_side_panel.py`、`test_sam_predictor.py`、`test_bundled_resources.py`、`tests/test_selftest.py`

**Interfaces:**
- Consumes: Task 1 `LazySam2Predictor`、`models_available`；Task 3 的画布接口
- Produces: 窗口控件 `_sam_method_row`（QWidget）、`_rad_sam_points`、`_rad_sam_trace`

新增文字（`sam_unavailable` 同时去掉 MobileSAM 字样）：

| key | 中 | 韩 | 英 |
|---|---|---|---|
| `lbl_sam_method` | 方式 | 방식 | Method |
| `sam_method_points` | 点选 | 클릭 선택 | Click |
| `sam_method_trace` | 两点描线 | 두 점 잇기 | Trace |
| `sam_trace_hint` | 沿裂缝依次左键点击，自动连成线；Enter 确认，Ctrl+Z 撤回，Esc 取消。 | 균열을 따라 차례로 좌클릭하면 선으로 이어집니다. Enter 확정, Ctrl+Z 되돌리기, Esc 취소. | Click along the crack to join the points; Enter confirms, Ctrl+Z undoes, Esc cancels. |
| `sam_trace_too_far` | 两点太远，请在中间加一点。 | 두 점이 너무 멉니다. 중간에 점을 추가하세요. | The points are too far apart; add one in between. |
| `sam_failed` | SAM 运行失败，请用画笔标注。详情见日志。 | SAM 실행에 실패했습니다. 브러시를 사용하세요. 자세한 내용은 로그를 확인하세요. | SAM failed; use the brush instead. See the log for details. |

- [ ] **Step 1: 写失败测试**（`_make_window` 改为替换 `sam2_predictor.models_available`）

  ```python
  def test_sam_can_use_the_crack_line():                   # replaces test_sam_cannot_use_the_crack_line
      # the crack entry is enabled; entering SAM keeps class 1; the picker shows class 1
  def test_entering_and_leaving_sam_keeps_the_category():  # replaces test_leaving_sam_gives_back_the_crack_line
  def test_the_method_row_shows_for_the_crack_line_only():
  def test_number_key_switch_commits_the_pending_crack_first():
      # preview on class 1, press 2 -> layer 1 written, layer 2 empty, status shows sam_auto_committed
  def test_undo_across_methods_moves_the_radio_buttons():
  def test_changing_to_an_area_class_turns_tracing_off():
  def test_sam_notices_show_in_the_status_bar():
  def test_the_window_opens_without_the_models():          # SAM disabled, brush enabled
  def test_a_user_class_still_takes_sam():                 # class 3 receives the commit
  ```

- [ ] **Step 2: 运行，确认失败**
- [ ] **Step 3: 实现。** `_init_sam` 在 `models_available()` 时注入 `LazySam2Predictor("generic")` 和 `LazySam2Predictor("crack")`，
  否则按现有方式禁用 SAM。`_set_current_class` 在修改类别**之前**调用 `leave_sam_class`。删除 `_sam_took_crack` 及两处「裂缝改为剥落」的替换。
  方式按钮随 `history_changed` 更新，更新时屏蔽信号。
- [ ] **Step 4: selftest 把「MobileSAM ONNX models」改为检查四个文件，并新增一项「SAM2.1 ONNX inference」：
  两个模型各对 256×256 灰图执行一次 `set_image` + `predict`，并 import `crack_trace`**
- [ ] **Step 5: 删除 MobileSAM 文件及只测它的测试；`grep -rniE "mobile.?sam" labeling_tool tools packaging tests` 没有结果**
- [ ] **Step 6: 运行 `TEST`，通过；三种语言下侧边栏宽度测试与基线一致**
- [ ] **Step 7: 提交** `feat(ui): label cracks with SAM; SAM2.1 replaces MobileSAM`

---

### Task 5: 从程序中删除 Few-shot

**Files:**
- Delete: `annotation_tool/`、`labeling_tool/ui/sam2_weights_dialog.py`、`test_app_fewshot_flow.py`、`test_sam2_weights_dialog.py`、`test_login_loading_state.py`
- Modify: `labeling_tool/app.py`（`:8, 28-93` 及 `main` 中的 few-shot 分支）、`labeling_tool/ui/login_dialog.py`（`:10, 16, 50-52, 84-115, 149-165, 275-289, 531-598`）、`labeling_tool/selftest.py`（`FULL_MODULES`、三个 sam2 / few-shot 检查）、三个 strings 文件、`.gitignore`、`run.sh` 和 `run.bat` 的注释
- Test: `test_app_main.py`、`test_login_modes.py`、`test_sign_in.py`、`test_local_jobs.py`、`test_remember_range.py`、`test_window_icon.py`、`test_net_download.py`、`tests/test_app_paths.py`、`tests/test_i18n_coverage.py`、`tests/test_selftest.py`

- [ ] **Step 1: 写失败测试**

  ```python
  def test_the_jobs_page_has_no_tab_bar():
      assert not dlg.findChildren(QTabWidget) and not hasattr(dlg, "btn_fewshot")
  def test_the_app_never_imports_torch():
      # subprocess: import labeling_tool.app, labeling_tool.selftest, labeling_tool.ui.main_window
      # -> none of torch, sam2, annotation_tool in sys.modules
  ```

- [ ] **Step 2: 实现。** 任务页直接放入 `self.pages`，不再经过 `QTabWidget`。删除 `MODE_FEWSHOT`、`fewshotRequested`、`fewshot_available`、
  `enter_loading_state` / `exit_loading_state` 及其控件（只有 few-shot 使用）。
  删除 `fs_*`、`weights_*`、`app_fewshot_*`、`login_fewshot_*`、`login_tab_*`、`login_loading_*` 中不再被引用的文字。
  **保留** `core/net_download.py`，更新程序（`update/ui.py`）仍在使用。
- [ ] **Step 3: 更新受影响的测试：只删除针对 few-shot 的断言，其余断言保留**
- [ ] **Step 4: 运行 `TEST`，通过；`grep -rniE "few.?shot|annotation_tool|sam2_weights" labeling_tool tests run.sh run.bat` 只剩 `update/patch.py` 和打包相关测试（Task 6 处理）**
- [ ] **Step 5: 提交** `feat!: remove the few-shot tool`

---

### Task 6: 从打包和 CI 中移除 torch

**Files:**
- Modify: `packaging/labeling_tool.spec`、`packaging/build-lock.txt`、`packaging/build-lock-linux.txt`、`packaging/build-constraints.txt`、`packaging/lock_parity.py:34-84`、`packaging/layers.py:52-57`、`labeling_tool/update/patch.py:41`、`packaging/ci/linux-build.sh`、`packaging/ci/local-build.sh:220`、`packaging/ci/local-build.ps1`、`.github/workflows/release.yml`、`.github/workflows/builder.yml`
- Test: `test_layers.py`、`test_update_zip.py`、`test_update_patch.py`、`test_update_layered.py`、`test_lock_parity.py`、`test_deb.py`、`test_installer_script.py`、`test_linux_builder.py`、`test_local_build_sh.py`、`test_reuse_deb.py`、`test_bundled_resources.py`

- [ ] **Step 1: 写失败测试**

  ```python
  def test_locks_carry_no_gpu_stack():
      # neither lock names torch, torchvision, triton, hydra-core, omegaconf or nvidia-*
  def test_the_spec_collects_the_four_sam_models_and_no_torch():
  def test_app_layer_is_labeling_tool_only():
      assert "_internal/annotation_tool/" not in app_layer_prefixes("linux")
  def test_a_full_deb_install_still_clears_the_old_annotation_tool():   # PREINST keeps the rm line
  ```

- [ ] **Step 2: 实现。**
  - spec 文件删除 `annotation_tool`、sam2、hydra、omegaconf 的收集和相关 excludes；`hiddenimports` 加入 `skimage.graph` 和 `skimage.filters`。
  - 锁文件：在全新的 3.12 环境中只安装 `requirements.txt` 与打包工具，删除不再需要的条目。**保留的包一律不改版本。**
    Windows 锁文件不能在 Linux 上验证，提交说明中注明，由 CI 确认。
  - `layers.py` 与 `patch.py` 的前缀必须一致（现有测试会检查）；`packaging/deb.py` 的 `PREINST` 不改，用于清理旧版残留。
  - CI 删除 torch / sam2 的安装步骤和 `SAM2_BUILD_CUDA`，测试命令去掉 `annotation_tool/tests`。
    大小上限和压缩相关的步骤不动，等实际构建后再调。
- [ ] **Step 3: 运行 `TEST`，通过**
- [ ] **Step 4: 本机验证打包**：开发机没有 Docker，不能运行 `packaging/ci/local-build.sh`。改为在本地磁盘的临时目录中，
  用按锁文件安装的 3.12 环境直接执行 `pyinstaller --noconfirm packaging/labeling_tool.spec`，再运行产物的 `--selftest=full`。
  要求全部通过；记录 onedir 大小；`_internal/` 下没有 `torch`、`nvidia`、`sam2`、`annotation_tool`。
  正式的 deb 和 Windows 安装包由 CI 验证，汇报时写明这一点。
- [ ] **Step 5: 提交** `build!: drop torch, CUDA and sam2 from the package`

---

### Task 7: 验收与文档

**Files:**
- Create: `tools/eval_crack_sam.py`
- Modify: `README.md`、`README.zh-CN.md`、`README.en.md`、`labeling_tool/models/sam/README.md`、`docs/README.md`、`docs/RELEASING.md`、`docs/i18n-glossary.md`

- [ ] **Step 1: 验收脚本。** 用**工具自己的** `Sam2OnnxPredictor` 和 `trace` 重跑 268 个漏检样本，口径与 `checkPoints/SAM2.1_CrackTuning/scripts/score.py` 相同。
  样本目录通过参数传入，脚本不含本机路径，数据不进仓库。
- [ ] **Step 2: 运行。** 要求：点 1 下 ≥ 0.60，点 3 下 ≥ 0.75，两点描线 ≥ 0.75。预期约 0.65 / 0.81 / 0.80；若与预期相差超过 0.03，先查预处理差异，不要直接放行。
- [ ] **Step 3: 真实界面检查。** 打开一张现场照片：点选裂缝、描线、切换类别、撤销、确认、保存，再重新打开核对 mask。保存截图给用户看。
- [ ] **Step 4: 文档。** 三份 README：删除 Few-shot 和首次下载模型的说明，加入裂缝点选与描线、宽度偏粗的提示、实际安装包大小。
  发布说明草稿写明：需要完整安装一次；`checkpoint/sam2.1_hiera_base_plus.pt` 可手动删除；Few-shot 可从标签 `fewshot-last` 取回。
- [ ] **Step 5: 运行 `TEST`；提交** `docs: SAM2.1 crack labeling and few-shot removal`

**发布前仍需用户参与（不在本计划内执行）**：推送分支和标签；手动运行一次 CI，验证 Windows 安装包；
在一台标注员电脑上实测首次点击时间，超过 2 秒则另做后台编码。
