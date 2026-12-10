# 照片删除（实时 · 服务器彻底删除 · 仅管理员）与照片编号修复 — 设计

日期：2026-12-10（同日修订：改为实时删除，补充权限配置、错误提示和编号修复）
状态：草案，等用户确认；删除部分需要后端先接受 v1.0.17 提案
前置：[2026-10-14-surface-and-delete-design.md](2026-10-14-surface-and-delete-design.md)（第一版：先标记、上传时删除；2026-10-15 撤下）

## 1. 背景与目标

现在工具里不能删除照片，只能登录云端服务器手动删。用户要求：

| 问题 | 决定（2026-12-10） |
|---|---|
| 服务器删到什么程度 | 彻底删除：S3 原图、stitched、`mask_*`/`high_*`/`15_*`、`OriginalPhoto`、`SessionPhoto` 及计测 · 보수 구역 · 评论；AI 重跑也不会让照片重新出现 |
| 工具里怎么删 | **实时删除**：每张照片点删除并确认后立即请求服务器删除（不再"先标记、上传时一起删"） |
| 谁能删 | 仅有删除权限的账号（权限在服务器的 Django admin 里分配，见 §3.2） |
| 401/403 | GUI 弹出说明文字，不显示原始错误内容（原始内容只写进日志） |
| 照片编号 | 同事反馈 `<作业ID>-<编号>` 有问题 → 已查明原因，见 §2.2，先修 |

## 2. 现状

### 2.1 删除与登录

- 服务器 v1.0.16：V4 `deletes[]` 只删 `SessionPhoto`，S3 文件和 `OriginalPhoto` 保留；V API 只有共享的 `X-Viewer-Api-Key`，无法区分是谁、有什么权限。
- 工具：第一版删除功能做完后被撤下，底层代码还在（`api/client.py` `register_annotations(deletes=…)`、`api/uploader.py` 先发删除 / `_confirmed_deletes`、`Workspace.remove_photo_files`、`ui_builder.py` 行末删除按钮）。`PhotoEntry.delete_pending` 是给"先标记"用的，改成实时删除后不再需要（旧 manifest 里留下的标记继续被忽略）。
- 登录：`labeling_tool/auth.py` 只认写死的 admin/admin（只是占位，没有安全性）。
- 错误显示：`ViewerApiError.__str__` = `"[401 UNAUTHORIZED] <服务器原文>"`，被直接放进弹窗（`main_window._on_upload_error` → `QMessageBox.critical(…, msg)`，`fetch_dialog` → `str(e)`）。

### 2.2 照片编号问题（已查明）

列表里的 `<作业ID>-<编号>` 来自 manifest 的 `report_photo_num`（`ui/main_window.py` `_list_item_parts`），也就是服务器 V1 的 `reportPhotoNum`。服务器按拍摄时间从 1 开始连续编号；**有照片在服务器上被删除时，后面所有照片的编号都会往前挪**。

用只读接口对照本机数据（2026-12-10）：

- **服务器本身没问题**：新服务器 8 个作业的编号全部连续，没有重复，和时间顺序一致。
- **作业 95**：本机 1002 张，服务器现在只有 655 张。有 347 张已在服务器上手动删除，但本机仍然显示，也没有标成「서버에 없음」。剩下的 655 张里有 **643 张编号和服务器不一致**，相差 1 到几百。例如本机的 `95-278` 在服务器上是 246 号。
- **作业 72**：本机有两张照片都显示为 `72-5`。一张已从服务器删除，但还保留着旧编号 5；另一张在上传后的刷新中被改成了新编号 5。

原因（工具端的问题）：

1. **编号只在上传成功后刷新**（`_start_photo_refresh` 只在 `_on_upload_done` 里调用）。打开作业时不会刷新；服务器上删了照片、AI 重跑后，本机编号就一直是旧的。
2. **刷新时跳过服务器已经没有的照片**（`photo_edits.apply_photo_refresh`："Photos the server did not list stay as they are"）。这些照片保留旧编号，和其他照片的新编号重复，也不会标成「서버에 없음」（`server_missing` 只在上传被 skipped 时才会设置）。
3. **按范围重新获取时**，`Manifest.keep_from` 会把范围外的旧照片原样保留，旧编号也一起留下。但 fetch 时其实已经拿到了整个作业的列表（`_fetch_all_photos` 之后才在客户端过滤），完全可以顺便更新这些照片的编号。
4. **范围视图按编号保存**（`focusRange.fromNum/toNum` 和 `focus_for_range`）。编号一变，重新打开时显示的就是另一批照片。

## 3. 服务器接口（提案 v1.0.17）

全文是韩文：`~/Downloads/api-reference_v1.0.17-photo-purge-proposal.ko.md`（仓库外，不提交）。

### 3.1 接口

1. **V-L1 `POST /api/viewer/login/`**（`X-Viewer-Api-Key` + username/password）→ `token`、`expiresAt`、`user.{id, username, name, isStaff, canUseLabelingTool, canDeletePhotos}`。账号没有工具权限时返回 403（`details.reason = NO_LABELING_TOOL_PERMISSION`）。**V-L2** 是登出接口。
2. **V4 带 `deletes` 时必须带 `Authorization: Bearer`**：没有 token 或已失效返回 401；没有删除权限返回 403（`NO_DELETE_PERMISSION`），并且每次请求都重新检查权限。
3. **`deletes` 改为彻底删除**：DB 事务提交后再异步删 S3（按 DB 里记录的实际 key 删），并让 CloudFront 失效；写一条 `DeletedPhoto` 删除记录，用于审计，也防止 I6 把删掉的照片重建出来。

### 3.2 怎么给账号加权限（服务器端，Django admin）

账号本来就是 Django `User`，现场权限用的是 `isStaff` / `Site.managers` / `Inspection.viewers`。建议用 Django 自带的 Permission + Group，不需要建新表：

1. 代码里定义两个权限（一次迁移），例如加在 `SessionPhoto.Meta.permissions` 里：`use_labeling_tool`（使用标注工具）、`purge_sessionphoto`（在标注工具里彻底删除照片）。不复用自动生成的 `delete_sessionphoto`，避免和 admin 后台自身的删除权限混在一起。
2. 建两个组：「라벨링 작업자」= `use_labeling_tool`；「라벨링 관리자」= `use_labeling_tool` + `purge_sessionphoto`。
3. 分配方法：`/admin/` → Users → 选择账号 → Groups 里加入对应的组 → 保存。superuser 自动拥有所有权限。
4. 服务器的判断方式：`can_use = is_active and has_perm(use_labeling_tool)`，`can_delete = can_use and has_perm(purge_sessionphoto)`。
5. 分阶段上线：先只让登录和删除要求 token；等所有 PC 都升级后，再让 V0 到 V6 全部要求 token，并按现场权限过滤 V0。在那之前，「工具使用权限」只能拦住登录页，挡不住直接拿 API key 调接口。

## 4. 工具端设计

### 4.1 先修编号（独立分支 `fix/photo-numbers`，可以单独发版，不依赖后端）

- **打开作业时刷新**：联网时（有 client），窗口打开就在后台跑一次 `_start_photo_refresh`（用现有的 generation 机制，过期的结果直接丢弃）。上传后的刷新保持不变。
- **刷新时处理服务器已经没有的照片**：`apply_photo_refresh` 拿到的是完整列表（`fetch_all_photos` 会翻完所有页）。不在列表里的照片标为 `server_missing=True`，列表里显示灰色的「서버에 없음」，**不显示编号**（显示 `95-—`），这样就不会和别的照片重复。本地文件保留；服务器重新列出这张照片时自动恢复。这里只用于"完整列表"的结果：调用方必须传入整个作业的列表，不能传某个范围的列表。
- **重新获取作业时一起更新**：`fetch_dialog._on_fetch` 在 `keep_from` 之后，用已经拿到的 `all_photos` 调用一次 `apply_photo_refresh`，更新范围外旧照片的编号和 `server_missing`。
- **范围视图改为按照片保存**：manifest 的 `focusRange` 增加 `timestamps`（获取时那批照片的拍摄时间），重新打开时按 timestamp 恢复。只有旧 manifest（没有这个字段）才退回按编号。范围栏的文字显示"获取时的范围 + 张数"。
- **列表顺序**：服务器按拍摄时间编号，刷新后顺序不会变，所以不需要重新排序；「서버에 없음」的照片留在原来的位置。
- 测试：作业 72 那样的重复编号、作业 95 那样大面积删除后的编号偏移、范围重新获取、旧 manifest 的范围恢复。

### 4.2 登录与权限（分支 `feat/server-login`）

- 新增 `ServerAuthenticator`：用登录页填的 BASE URL + API key 调用 V-L1。`User` 增加 `name`、`can_delete_photos`、`token`。token **只放在内存里**，不写入 `config.json` 或 `ui-settings.json`，日志里打码。
- V-L1 返回 404（旧服务器）→ 退回现在的登录方式，`can_delete_photos=False`。网络不通 → 和现在一样，可以离线打开本地作业，不能删除。
- 后端两套部署都上线 V-L1 之后，在下一个版本移除 admin/admin（待用户确认）。

### 4.3 实时删除（分支 `feat/photo-delete-purge`）

- **入口**：只有 `can_delete_photos` 为真并且联网时，列表行末才显示删除按钮（Lucide `trash-2`）。`server_missing` 的照片不显示按钮。快捷键暂时不加（`Delete` 已经用于删除 보수 구역 bbox，不能冲突）。
- **确认框**（每张都要确认）：显示「`95-246` 파일명」，说明原图和标注都会从服务器删除、无法恢复，公开页面和报告会立刻生效，后面照片的编号会往前挪。按钮是「삭제」/「취소」，默认是取消。如果这张照片还有未保存或未确认的编辑，框里加一句"편집 내용도 함께 사라집니다"。
- **请求**：后台线程调用 V4，`items=[]`、`deletes=[{"timestamp": ts}]`，每次用新的 `editBatchId`，带 `Authorization: Bearer`。请求进行中：这一行显示"삭제 중…"，所有删除按钮暂时不可用（一次只删一张）。
- **与上传互斥**：上传进行中不能删除（按钮不可用）；删除进行中不能开始上传。两者都要走 V4，同时进行会让上传批次里出现已经删除的照片。关闭窗口时如果删除还在进行，按现有的"上传中不能关闭"方式处理。
- **成功**（响应 `deleted` 或 `skipped` kind=`deletes` 里有这张）：`Workspace.remove_photo_files` 删除本地文件，`Manifest.remove` 并保存，从列表移除。如果删的是当前照片，就跳到下一张（最后一张则跳到上一张）。清掉这张照片的撤销历史，然后在后台刷新编号（§4.1）。状态栏显示「사진 1장을 삭제했습니다」。
- **失败**：本地什么都不动，弹出说明（§4.4）。
- 第一版留下的「先标记 → 上传时删除」代码（`delete_pending`、上传器里的删除批次）不再使用，可以另开一个清理分支删掉；`_on_upload` 继续传 `deletes=()`。

### 4.4 错误提示（随 `feat/server-login` 一起做，所有 API 弹窗都用）

- 新增 `labeling_tool/api/error_text.py`：`user_message(exc, action) -> str`，把异常转换成 i18n 说明文字；原始内容（HTTP 状态、code、服务器原文）只用 `vlog()` 写进日志。

| 情况 | 提示（韩文界面，示意） |
|---|---|
| 401（登录接口） | 아이디 또는 비밀번호가 올바르지 않습니다. |
| 401（其他接口，token 过期或失效） | 로그인이 만료되었습니다. 다시 로그인해 주세요. |
| 403 `NO_LABELING_TOOL_PERMISSION` | 이 계정에는 라벨링 툴 사용 권한이 없습니다. 관리자에게 문의해 주세요. |
| 403 `NO_DELETE_PERMISSION` / 其他 403 | 이 계정에는 사진 삭제 권한이 없습니다. 관리자에게 문의해 주세요. |
| 401（API key 错误，登录前） | 서버 주소 또는 API 키를 확인해 주세요. |
| 网络不通或超时 | 서버에 연결할 수 없습니다. 네트워크를 확인해 주세요. |
| 5xx 和其他错误 | 서버 오류로 실패했습니다. 잠시 후 다시 시도해 주세요. (자세한 내용은 로그) |

- 弹窗只显示说明文字，并保留「?」帮助里现有的「로그 폴더 열기」路径。
- 收到 403 `NO_DELETE_PERMISSION`（比如登录后被收回权限）时，隐藏删除按钮（`can_delete_photos=False`）。
- 先替换上传失败（`_on_upload_error`）和获取失败（`fetch_dialog`）这两处弹窗；需要在 upload worker 里把异常对象传给 UI，不再只传字符串。

## 5. 实施顺序

1. `fix/photo-numbers`（§4.1）：不依赖后端，先做先发版，解决同事反馈的问题。
2. 后端确认 v1.0.17 后，在测试部署上线。
3. `feat/server-login`（§4.2 + §4.4）：服务器没有 V-L1 时行为不变，可以先合并。
4. `feat/photo-delete-purge`（§4.3）：删除按钮由 `can_delete_photos` 控制，后端上线前看不到。
5. 每个分支都用 TDD 开发并送审查；README 三种语言和 i18n glossary 一起更新。
6. 真实服务器测试：**只在用户指定的测试作业上**删除。删完检查 V1 已经没有这张照片、V0 的 `photoCount` 减少；S3 和 CloudFront 由后端确认已删除。

## 6. 待定

- S3 versioning：立即彻底删除，还是保留 N 天可恢复（提案建议 30 天）——由后端决定。
- 上线账号登录后，是否移除 admin/admin（建议移除）。
- 以后是否支持多选批量删除（目前不做）。

## 7. 测试要点

- 编号：刷新后不再出现重复编号；服务器没有的照片显示「서버에 없음」且没有编号；重新获取范围时也会更新范围外照片的编号；按 timestamp 恢复范围视图，旧 manifest 退回按编号恢复。
- 登录：V-L1 成功 / 401 / 403 / 404 退回 / 网络错误；token 不写盘、日志中被打码。
- 删除：按钮按权限和联网状态显示或隐藏；取消就不发请求；成功后本地文件、manifest、列表都删掉，跳到正确的照片，撤销历史清掉；失败时本地不变；和上传互斥；删除进行中不能关闭窗口。
- 错误提示：每种 401/403/网络/5xx 都显示对应文字，弹窗里不出现 `[401`、`UNAUTHORIZED` 或服务器原文；日志里有原始内容。
- 回归：不删除时，V4 请求和 v1.0.16 逐字段一致（不带 `Authorization`）；900 px 窗口在韩、英、中三种语言下都不出现滚动条。
