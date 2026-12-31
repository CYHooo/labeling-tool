# 界面术语表 / UI Glossary（ko · zh · en）

所有界面文案以本表为准。改词时**先改这里**，再改 `labeling_tool/core/i18n/strings_*.py`。

- **韩语是生产用户的语言**，取词以建筑/结构检测领域的通用书面语为准，不用外来语音译（除非该音译已是行业惯用）。
- 现有界面里的韩文多为机器翻译，本表会覆盖它们；下表"现状"列标出会被替换的写法。

## 1. 缺陷与检测对象

| 概念 | 한국어 | 中文 | English | 现状 → 变更理由 |
|---|---|---|---|---|
| crack | **균열** | 裂缝 | Crack | 现为 `Crack(균열)`。`균열` 是韩国建筑领域标准用词，界面只留韩文，不再并列英文 |
| spalling | **박리** | 剥落 | Spalling | 现为 `Spalling(박리)`。`박리`（表层剥离）比 `박락`（块状脱落）更贴合本工具标注的表层缺陷 |
| efflorescence（3 号） | **백태** | 白华 | Efflorescence | 2026-12-31 服务器预置的面积类种类。**名称由服务器下发（`names.ko / en / zh`），程序里不写这些词**；本表只规定服务器上应登记的三语名称 |
| water leakage（4 号） | **누수** | 渗水 | Water leakage | 同上 |
| exposed rebar（5 号） | **철근 노출** | 钢筋外露 | Exposed rebar | 同上 |
| tile detachment（6 号） | **타일 탈락** | 瓷砖脱落 | Tile detachment | 同上 |
| mask | **마스크** | 掩膜 | Mask | 图像处理领域已惯用音译 `마스크`，保留 |
| 标注（动作/结果） | **라벨링** | 标注 | Labeling | 行业内 `라벨링` 已通用；`주석` 多指文字注释，不采用 |
| 种类（损伤种类） | **종류** (균열 · 박리 · 서버에 추가된 종류) | 种类 | Type | 2026-12-30 起由 `카테고리` / 类别 / Category 改为 `종류`（所有界面）。下拉框 + 「+」；数字键 1～9（只数在用的种类）；AI 自动选择可选全部种类，裂缝使用专用模型。切换时状态栏 `종류: {cat}`。2026-12-31 起：균열 · 박리 用本表的译名，其余种类的名称按界面语言取服务器的 `names`，没有该语言时显示韩文名（正式名称），切换语言立即生效 |
| 追加种类（对话框） | **종류 추가**: 한국어 이름 · 영어 이름 · 중국어 이름 · 색상 · 추가 / 취소 | 追加种类：韩文名称 · 英文名称 · 中文名称 · 颜色 · 添加 / 取消 | Add a type: Korean name · English name · Chinese name · Color · Add / Cancel | 「+」只在服务器回答 `canAdd: true` 时显示（离线、仅 Key、无权限、旧服务器都不显示）。韩文名称必填，每项最多 50 字，不做机器翻译预填。界面上不加说明小字：韩文栏占位符 `필수 · 정식 이름` / 必填 · 正式名称 / Required · the official name，其他两栏 `비우면 한국어 이름으로 표시` / 留空则显示韩文名称 / Empty: shown in Korean，完整说明放在提示（tooltip）里。已有同名种类时：`이미 있는 종류입니다. 「{cat}」을(를) 선택했습니다.` / 该种类已存在，已选择「{cat}」。/ This type already exists. "{cat}" has been selected. |
| 追加被拒绝 | `이 계정은 종류를 추가할 권한이 없습니다. 관리자에게 문의하세요.` · `같은 이름의 종류가 사용 중지되어 있어 추가할 수 없습니다. …` · `종류를 더 추가할 수 없습니다 (최대 252개).` | 此账号没有追加种类的权限，请联系管理员。· 同名的种类已停用，无法追加。… · 无法再追加种类（最多 252 个）。 | This account is not allowed to add types. … · A type with this name has been retired, so it cannot be added. … · No more types can be added (252 at most). | 对应服务器的 403 `NO_CLASS_PERMISSION`、409 `CLASS_RETIRED`、409 `CLASS_LIMIT_EXCEEDED`；不显示原始错误码。401 仍用「로그인이 만료되었습니다…」 |
| retired（停用的种类） | **사용 중지** (사용 중지된 종류) | 停用（已停用的种类） | retired (retired type) | 2026-12-31。用过的编号不删除，只停用：照片里有它时仍按名称和颜色显示（画布、显示开关，提示 `「{cat}」 표시 (사용 중지된 종류)`），不能选用，数字键跳过，保存和上传原样保留。当前种类被停用时改为 박리：`「{cat}」은(는) 사용 중지된 종류입니다. 「{to}」(으)로 바꿨습니다.` / 「{cat}」已停用，已切换到「{to}」。/ "{cat}" has been retired. Switched to "{to}". |

## 2. 任务与数据

| 概念 | 한국어 | 中文 | English | 说明 |
|---|---|---|---|---|
| session（服务器上的一次任务） | **작업** | 任务 | Job | 现状混用 `세션`/`작업`。对用户统一叫 `작업`；`sessionId` 这类**技术标识符保持英文原样** |
| session id | **작업 ID** | 任务 ID | Job ID | 列表里仍显示服务器返回的数字 |
| inspection name | **점검명** | 检测名称 | Inspection name | `점검` 是设施点检的标准用词，保留 |
| photo | **사진** | 照片 | Photo | |
| upload status (list) | **✓ 업로드됨** · **● 수정됨 (업로드 필요)** | ✓ 已上传 · ● 已修改（需上传） | ✓ uploaded · ● edited (needs upload) | 图片列表编号前的标记；表头悬停提示，后面再加 `빨간색 취소선: 서버에서 삭제됨` / 红色删除线：已从服务器删除 / red, struck through: deleted on the server |
| photo range (fetch) | **사진**: **전체** / **범위 지정**, **사진 번호** `a ~ b`（`b` 可为 **끝** / 最后 / End） | 照片：全部 / 指定范围，照片编号 | Photos: All / Range, Photo number | 「새 작업 가져오기」界面；接口参数 `fromNum`/`toNum` 不出现在界面上 |
| range view (labeling) | **사진 {a} ~ {b} ({n}장)** · **전체 보기** / **범위만 보기** · `{shown} / {total}장` | 照片 {a} ~ {b}（{n} 张）· 显示全部 / 只看范围 · `{shown} / {total} 张` | Photos {a} ~ {b} ({n}) · Show all / Range only · `Photos: {shown} / {total}` | 范围下载后标注窗口只列出该范围；上传也只传列出的照片 |
| previous / next photo | **이전 사진** / **다음 사진** | 上一张 / 下一张 | Previous / Next | 标注窗口导航按钮；中/英为了面板宽度用短形式 |
| edit tools | **편집 도구**: **보기** · **브러시** · **AI 자동 선택** · **보수 구역** | 编辑工具：查看 · 画笔 · AI 自动选择 · 修补区域 | Edit tools: View · Brush · AI select · Repair area | 2×2 工具按钮，选中的工具即编辑模式；`보기` = 不编辑。工具页不放标题和说明文字，每个工具按钮只有一句悬停提示：`편집하지 않고 사진을 봅니다` / `직접 그리거나 지웁니다 (B)` / `클릭한 곳의 손상을 AI가 자동으로 선택합니다` / `보수 구역을 지정합니다 (X)`；用法全部在「?」窗口。上方另一组 **표시 · 축척** / 显示 · 比例尺 / Display · Scale（在编辑工具之上） |
| AI select（原 SAM） | **AI 자동 선택** | AI 自动选择 | AI select | 2026-12-30 起界面不再出现 `SAM`。未确认的选择用所选种类的颜色显示（裂缝为红色），外加白色轮廓线；相关提示：`마지막 포인트를 취소했습니다.`、`확정하지 않은 선택 영역을 「{cat}」(으)로 기록했습니다.`、`선택 영역을 선택한 종류로 기록했습니다.`、`AI 자동 선택에 실패했습니다. 브러시를 사용하세요.`。「?」窗口底部一行 `AI 자동 선택: GPU({name})` / `AI 자동 선택: CPU`（界面没有 GPU 选项） |
| class visibility | **균열 · 박리 · (그 밖의 종류)** 체크박스 + **하이라이트** · **15cm 경계** | 各种类的显示开关 + 高亮 · 15cm 边界 | one switch per type + Highlight · 15cm boundary | 「표시 · 축척」组里每个种类一个开关（色块 + 名称，默认开启），随种类列表增减（已停用的种类只在照片里有它时出现；名称过长时按列宽截断，完整名称在提示里）；只影响画面，不影响保存和上传；开始编辑被隐藏的种类时自动显示。提示 `「{cat}」 표시 (화면에만 적용)` / 显示「{cat}」（只影响画面） / Show "{cat}" (display only) |
| fill | **채우기** (G) | 填充 | Fill | 画笔页的开关，只对面积类种类可用：在封闭区域内点一下，用当前种类填满；已标注的像素都是边界，碰到照片边缘的区域不填充。提示 `닫힌 영역 안을 클릭하면 현재 종류로 채웁니다 (G)`；状态栏 `닫힌 영역이 아니어서 채우지 않았습니다.` / 区域没有封闭，未填充。/ The region is not closed; nothing was filled.；裂缝时按 G：`균열에는 채우기를 사용할 수 없습니다.` / 裂缝不能使用填充。/ Fill cannot be used for cracks. |
| back to the AI result（原 복원） | **AI 결과로 되돌리기** | 恢复 AI 结果 | Back to AI result | 把这张照片的标注换回 AI 最初的检测结果，算作一次编辑，可用 Ctrl+Z 撤销；没有 AI 结果或只读照片时不可用。提示 `이 사진의 라벨링을 AI 검출 결과로 되돌립니다`；状态栏 `AI 검출 결과로 되돌렸습니다.` / 已恢复为 AI 的检测结果。/ Back to the AI result.；本来就相同时 `이미 AI 검출 결과와 같습니다.` |
| save draft / save and upload | **임시 저장** / **저장 및 업로드** | 暂存 / 保存并上传 | Save draft / Save and upload | 2026-12-30 起由 `저장` / `EC2 업로드` 改名，功能不变（后者先保存再上传）。进度文字不再带 `EC2`：`업로드 준비… (0/{total})`、`{phase} 중… ({done}/{total})` |
| job info | **작업 정보** | 任务信息 | Job info | 标注窗口左栏（图片列表栏）顶部一行：`{점검명}`（过长时右侧省略，悬停显示全文）+ `{n}장`，不显示任务编号；张数不含服务器上已删除的照片。图片列表表头 `번호` / `면` / `파일 이름`，列表项为照片编号（`5`，不带任务编号；已删除的显示 `—`）+ 文件名 |
| upload | **업로드** | 上传 | Upload | 音译已通用 |
| close with photos not uploaded | **업로드하지 않은 사진** · 버튼 **업로드 후 닫기** / **닫기** / **취소** | 未上传的照片 · 上传后关闭 / 关闭 / 取消 | Photos not uploaded · Upload and close / Close / Cancel | 关闭标注窗口时列表里还有 ● 时询问：`업로드하지 않은 사진이 {n}장 있습니다.` + `닫아도 수정 내용은 이 PC에 남습니다. 닫기 전에 업로드할까요?`（有 {n} 张照片尚未上传。关闭后修改内容仍保留在本机。关闭前要上传吗？ / {n} photo(s) have not been uploaded. Your changes stay on this PC if you close. Upload them before closing?）。上传进行中关闭：标题 `업로드 중` / 正在上传 / Uploading，`업로드가 끝난 뒤에 닫아 주세요.` / 请在上传完成后再关闭。/ Close the window after the upload finishes. |
| download / fetch | **가져오기** | 获取 | Fetch | 从服务器取数据用 `가져오기`；文件下载用 `다운로드` |
| local（本机已取得的任务） | **로컬 작업** | 本地任务 | Local jobs | 任务页的列表标题，后面只跟数量 `로컬 작업  (4)`，不加说明。列：`점검명` \| `사진 / 업로드` \| `최근 수정`，没有任务编号列；编号在行的悬停提示里 `작업 번호 {job}` / 任务编号 {job} / Job number {job}。照片数与上传数都不含服务器上已删除的照片。列表为空时只显示 `받은 작업이 없습니다.` / 还没有本地任务。 / No jobs yet.（不写操作说明） |
| jobs page buttons | **새 작업 가져오기** · **열기** · **로그아웃** | 获取新任务 · 打开 · 退出登录 | Fetch a new job · Open · Log out | 图标：`plus`、`external-link`、`log-out`。`로그아웃` 在右上角。任务页不显示登录用户、语言、版本、上传状态 |
| sign in / log out | **로그인** / **로그아웃** | 登录 / 退出登录 | Log in / Log out | 登录页只有 `ID`、`비밀번호`、`로그인` 按钮；底部是 `언어:` 和 `버전 {version}`（只在这一页）。服务器地址内置，界面上不出现 `BASE URL`、`X-Viewer-Api-Key` |
| signed in without the server（本机账号，服务器连不上时） | **서버에 로그인되어 있지 않아 …** | 尚未登录服务器，… | Not signed in to the server, so … | 获取新任务 `서버에 로그인되어 있지 않아 새 작업을 가져올 수 없습니다. 네트워크를 확인하고 다시 로그인하세요.`；上传 `서버에 로그인되어 있지 않아 업로드할 수 없습니다. 작업 목록에서 로그아웃한 뒤 다시 로그인하세요.` |
| server account / permission（服务器账号与权限） | **권한** · **로그인이 만료되었습니다** | 权限 · 登录已过期 | Permission · Sign-in expired | 服务器账号登录（v1.0.17）。失败时只显示说明文字，不显示 HTTP 状态码或服务器原文（原文写入日志）：`ID 또는 비밀번호가 올바르지 않습니다.`；网页首次登录未完成 `먼저 웹에서 최초 로그인(비밀번호 변경·약관 동의)을 완료하세요.`；失败过多被锁 `로그인 실패가 많아 잠시 막혔습니다. 15분 뒤에 다시 시도하세요.`；无工具权限 `이 계정에는 라벨링 툴 사용 권한이 없습니다. 관리자에게 문의하세요.`；无删除权限 `이 계정에는 사진 삭제 권한이 없습니다. …`；token 过期（任何请求得到 401）`로그인이 만료되었습니다. 로그아웃한 뒤 다시 로그인하세요.`，回到登录页时显示 `로그인이 만료되었습니다. 다시 로그인하세요.`；连不上 `서버에 연결할 수 없습니다. 네트워크를 확인하세요.`；本机文件读写失败 `이 PC의 파일을 읽거나 쓰지 못했습니다. 디스크 공간과 권한을 확인하세요.`；服务器错误、其他错误句末都加 `자세한 내용은 로그에 있습니다.` |
| password | **비밀번호** | 密码 | Password | 账号字段名保持 `ID` |
| output folder | **저장 폴더** | 保存文件夹 | Output folder | |
| delete photo（实时删除，v1.0.17） | **사진 삭제** · 버튼 **삭제** / **취소** · 행 **삭제 중…** | 删除照片 · 删除 / 取消 · 删除中… | Delete photo · Delete / Cancel · Deleting… | 只有有删除权限的服务器账号才显示列表行末的垃圾桶（提示 `서버에서 이 사진을 삭제합니다`）。确认框：`{photo} 사진을 서버에서 삭제할까요?` + 原图和标注一起删除、无法恢复、公开页面和报告立即反映、后面照片编号前移；该照片有尚未上传的修改时追加 `이 사진에서 아직 업로드하지 않은 수정 내용은 서버에 반영되지 않습니다.` / 这张照片尚未上传的修改不会再传到服务器。/ Changes to this photo that are not uploaded yet will not reach the server.。默认按钮为取消。删除成功后照片留在列表中（见下「photo not on the server」），本机文件保留。完成 `{photo} 사진을 삭제했습니다.`；失败标题 `삭제 실패`，内容用服务器错误说明文字（见上一行），服务器未确认时 `서버가 삭제를 확인하지 않았습니다. 사진은 그대로 둡니다.`；上传或删除进行中 `업로드나 삭제가 끝난 뒤에 다시 시도하세요.`；删除中关闭窗口 `삭제 중` / `사진 삭제가 끝난 뒤에 닫아 주세요.` |
| after an upload（拍摄面 / 服务器上已无） | 상태 표시줄: **촬영면 변경 {n}장** · **서버에 없는 사진 {n}장 (업로드에서 제외)** | 拍摄面已修改 {n} 张 · 服务器上已无的照片 {n} 张（不再上传） | {n} surfaces changed · Not on the server, left out: {n} | 附在原有上传完成信息后；只有拍摄面修改、没有上传图片时只显示 `업로드 완료 · {summary}` / 上传完成 · {summary} / Upload complete · {summary}（不说「0건」）。「服务器上已无」= 其他人已在服务器删除的照片：不承诺重新获取能解决，这些照片以后不再上传。随后后台刷新照片编号，失败时：`사진 번호를 새로 받지 못했습니다. 작업을 다시 가져오면 맞춰집니다.` / 未能刷新照片编号，重新获取任务即可更新。/ Could not refresh photo numbers; fetching the job again updates them. |
| photo not on the server（列表行） | 빨간색 + 취소선, 번호 `—` | 红色 + 删除线，编号 `—` | red, struck through, number `—` | 服务器上已删除的照片（用删除按钮删除，或其他人删除）：整行红色并带删除线，不加文字标签，不显示 ● 标记，只读，不上传、不计入张数；本机文件保留（AI 重新分析可能恢复该照片），服务器再次列出时恢复正常。提示 `서버에서 삭제된 사진입니다. 볼 수만 있고 수정할 수 없습니다.` / 该照片已从服务器删除，只能查看，不能修改 / This photo was deleted on the server; it can be viewed but not edited |
| log / app log | **로그** / **프로그램 로그** | 日志 / 程序日志 | Log / App log | 帮助窗口按钮 `로그 폴더 열기` / 打开日志文件夹 / Open log folder；文件名 `app.log`、`vapi.log` 不翻译 |

## 3. 测量与几何

| 概念 | 한국어 | 中文 | English | 说明 |
|---|---|---|---|---|
| scale（px/cm 换算） | **축척** | 比例尺 | Scale | 现为 `스케일`。`축척` 是测量/制图的标准词，更准确 |
| manual measurement | **수동 측정** | 手动测量 | Manual measurement | 比例尺只读；按钮只在服务器没有给比例尺的照片上显示，以前手动测量过的值继续有效。英文按钮因面板宽度用短形式 `Measure`。手动测得的축척数值以琥珀色显示，提示文字 `수동 측정값 (서버 값 대신 사용)` / 手动测量值（替代服务器的值） / Measured by hand (used instead of the server's value) |
| shooting surface | **촬영면**: **바닥** / **벽** / **천장** / **모름** | 拍摄面：地面 / 墙面 / 天花板 / 未知 | Surface: Floor / Wall / Ceiling / Unknown | 「표시 · 축척」组的一行，三个按钮 + 倾角（`{deg}°`，无值 `—`；人工修改的提示 `수정된 값입니다` / 已人工修改 / Corrected by hand）。图片列表列标题 `면` / 面 / `Side`（英文用短词以免挤），无值显示 `?`。修改过的值用琥珀色 |
| bounding box / 补修区域 | **보수 구역** | 修补区域 | Repair area | 现状为 OBB/bbox 等技术词，对用户改用 `보수 구역` |
| brush / eraser | **브러시** / **지우개** | 画笔 / 橡皮擦 | Brush / Eraser | |
| undo / redo | **실행 취소** / **다시 실행** | 撤销 / 重做 | Undo / Redo | 掩码编辑（画笔、填充、AI 自动选择的确认、AI 결과로 되돌리기）；Ctrl+Z / Ctrl+Y。所有工具含义相同：AI 自动选择 / 보수 구역 先撤销未确认的点（포인트 / 점），再撤销掩码编辑 |
| confirm / clear all | **확정** (Enter) / **전체 취소** (Esc) | 确认 / 全部取消 | Confirm / Clear all | Enter 在 AI 自动选择与 보수 구역 都是确认；Esc 丢弃全部未确认的点 |
| job list (button in the labeling window) | **작업 목록** | 任务列表 | Job list | 左上角按钮：保存并关闭当前任务，回到任务列表，不需要重新登录 |
| pan the view | **휠 버튼 드래그** / Ctrl+드래그 (보기: 왼쪽 드래그) | 中键拖动 / Ctrl+拖拽（查看：左键拖动） | Middle-drag / Ctrl+drag (View tool: left-drag) | 中键拖动在所有工具可用；左键拖动只在보기。macOS 上键名由程序自动转换，文案表仍写 PC 键名：`Ctrl+S` → `⌘S`、`Ctrl+Shift+Z` → `⇧⌘Z`、`Ctrl+드래그` → `⌘+드래그`、`Del` → `⌫`（`core/i18n/key_names.py`） |
| auto-confirm on switch | **확정하지 않은 선택 영역 / 보수 구역** | 未确认的选择区域 / 修补区域 | Unconfirmed selection / repair area | 换照片、关闭窗口、离开 AI 自动选择工具，或在裂缝与其他种类之间切换时自动确认，状态栏提示 |
| help ("?" window) | **도움말 / 사용법** | 帮助 / 用法 | Help / Usage | 界面里不放说明性小字，操作说明只在这里：两列表格（项目 / 说明），字号 14px。文案 `hint_text` 每行 `项目<TAB>说明`，项目为空表示接上一行。状态栏只显示结果（已保存、上传进度、错误），不显示操作说明 |

## 4. 程序与更新

| 概念 | 한국어 | 中文 | English | 说明 |
|---|---|---|---|---|
| install | **설치** | 安装 | Install | |
| update | **업데이트** | 更新 | Update | |
| checking for updates（登录时） | **업데이트 확인 중…** | 正在检查更新… | Checking for updates… | 账号验证通过后、进入任务页之前，登录按钮下方的灰色一行（不是错误色） |
| required update（登录时必须更新） | 버튼 **업데이트** / **취소** · **업데이트해야 계속할 수 있습니다. 업데이트가 끝나면 다시 로그인하세요.** | 更新 / 取消 · 需要先更新才能继续。更新完成后请重新登录。 | Update / Cancel · You need to update to continue. Log in again when the update is done. | 只有两个按钮，没有 `나중에`、`이 버전 건너뛰기`（启动时和每 4 小时的检查仍有）。`취소` 留在登录页 |
| update not possible, continuing（放行） | **지금 버전으로 계속합니다.** | 将以当前版本继续。 | Continuing with the current version. | 登录时检查失败：`새 버전이 있는지 확인하지 못했습니다. 지금 버전으로 계속합니다.` + 原因一句（`인터넷에 연결되지 않았거나 응답이 늦습니다.` / `업데이트 정보를 읽지 못했습니다. 자세한 내용은 로그에 있습니다.`），不显示异常名。Linux 密码框被取消：`관리자 비밀번호를 입력하지 않아 업데이트하지 못했습니다. 지금 버전으로 계속합니다.` |
| version | **버전** | 版本 | Version | |
| settings | **설정** | 设置 | Settings | |
| language | **언어** | 语言 | Language | |
| weights（模型权重） | **가중치** | 权重 | Weights | |
| lite / full（安装包变体） | **lite / full** | lite / full | lite / full | 不翻译，与下载文件名一致 |
| loading（模型加载） | **로딩** | 加载 | Loading | 指把权重载入内存的过程；进行中用 `로딩 중…`，句尾省略号统一用 `…` |
| full reinstall（完整重装） | **전체 설치** | 完整重装 | Full reinstall | 仅当运行时层（依赖库 / SAM 模型）变化时需要，约 250 MB；应用层更新只有几 MB |
| Applications folder（macOS） | **‘응용 프로그램’ 폴더** | 「应用程序」文件夹 | Applications folder | 与 macOS 各语言界面里的文件夹名称一致；韩语用 ‘ ’、中文用「」括起 |
| installer file（macOS 的 dmg） | **설치 파일(dmg)** | 安装文件（dmg） | installer file (dmg) | 不说「磁盘映像 / 디스크 이미지」；`dmg` 不翻译 |
| cannot update itself（macOS） | **자동으로 업데이트할 수 없습니다** | 无法自动更新 | cannot update itself | macOS 更新前的检查（`update_mac_blocked_*`）：先说不能更新，再说原因，最后说怎么办。不在「应用程序」文件夹 / 直接在 dmg 里运行 → 让用户把程序移入「应用程序」文件夹后重新打开；没有文件夹权限或其他情况 → 给出下载地址 |
| install it yourself | **직접 내려받아 설치** | 手动下载…并安装 | Download … and install it yourself | 与现有 `직접 내려받으세요` / 手动下载 一致 |
| installing the update（macOS） | **업데이트를 설치하는 중입니다…** | 正在安装更新… | Installing the update… | 替换整个 .app（挂载、复制、校验）时的等待提示；Windows/Linux 的程序层更新仍用 `업데이트를 적용하는 중입니다…` / 正在应用更新… |
| previous version left by an update（macOS） | `LM_LabelingTool-previous` | `LM_LabelingTool-previous` | `LM_LabelingTool-previous` | 文件名，不翻译。只在更新中断、程序没能放回原位时向用户提到（`update_mac_rollback_failed_msg`）：打开它即可自动恢复 |
| open the app again（macOS） | **프로그램을 다시 열어 주세요** | 请重新打开程序 | Please open the app again | 新版本已装好但没能自动启动时。macOS 文案里统一说 프로그램 / 程序 / the app，动词用 열다 / 打开 / open |

## 5. 文体规则

- **韩语**：界面文字用 `해요체` 的正式形（`-습니다` / `-하세요`），与现有产品文案一致；按钮用体言结尾（`저장`、`열기`），不加句号。
- **中文**：简体，按钮用动词（`保存`、`打开`），句末不加句号。
- **English**：句首大写、其余小写（sentence case），按钮不加句号。
- **占位符**：三语必须使用同一组 `{name}`，顺序可不同。测试会校验。
- **技术标识符不翻译**：`sessionId`、`SHA256`、文件名与路径。（`BASE URL`、`X-Viewer-Api-Key` 自 0.2.28 起不再出现在界面上。）
- **日志与异常文本保持英文**（`vapi.log`、堆栈信息），便于检索排查。
- **菜单快捷字母（mnemonic，如英文 `&File`）只在英文里保留 `&`**：Alt 加字母的菜单快捷键（如 Alt+F）依赖该字母出现在标签文字里，中/韩文标签（`파일`/`文件`）没有这样的字母，所以中/韩文不使用 `&`，也没有等效的 Alt 快捷键。
