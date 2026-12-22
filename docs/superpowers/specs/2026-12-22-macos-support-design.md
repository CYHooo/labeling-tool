# macOS 版设计（M 系列 + Intel）

> 2026-12-22 修订：v0.2.25 起不再提供 Intel Mac 版，也不含 Few-shot。下文关于 Intel 和 `production` 变体的内容仅作记录。

日期：2026-12-22　状态：开发中

## 1. 目标与已定事项

| 项目 | 决定 |
|---|---|
| 机型 | Apple Silicon（arm64）与 Intel（x86_64）各一个安装包 |
| 系统 | macOS 13 以上（`opencv-python 4.11.0.86` 的 wheel 要求 13.0） |
| Few-shot | arm64 有；Intel 没有（PyPI 上 Intel 的 torch 最高 2.2.2，本项目锁定 2.5.1） |
| 签名 | 没有 Apple Developer 账号：只做 ad-hoc 签名，不公证 |
| 实机验证 | 用户有 M 系列 Mac；Intel 只有 CI 验证 |
| 上线方式 | 先出测试包（workflow artifact），用户确认后再随正式版发布 |

不做：Mac App Store、universal2 合并包、MPS（GPU）推理。Few-shot 先用 CPU，与没有 NVIDIA 显卡的 PC 相同。

## 2. 平台标识

现有代码只有两个分支：`win32`，否则 `linux`。macOS 会被误判为 Linux，因此所有判断都要改为明确的三类。

| 标识 | 条件 |
|---|---|
| `macos-arm64` | `sys.platform == "darwin"` 且 `platform.machine() == "arm64"` |
| `macos-x86_64` | `sys.platform == "darwin"`，其他情况 |

在 M 系列上用 Rosetta 运行 Intel 包时，`machine()` 返回 `x86_64`，继续收到 Intel 包的更新，不会混装。

## 3. 安装包

- 文件名：`LM_LabelingTool-v{version}-macos-{arm64|x86_64}.dmg`。
- 内容：`LM_LabelingTool.app` + 指向 `/Applications` 的快捷方式。
- PyInstaller spec 在 darwin 上追加 `BUNDLE`；`Info.plist` 写入版本号、最低系统版本、`NSHighResolutionCapable`。
- `icon.icns` 由 `packaging/make_icon.py` 生成（Pillow 可在任何系统上写 ICNS）。
- `build-info.json` 必须在签名之前放入包内，之后包内任何文件都不能再改。
- Intel 包的 spec 不收集 `annotation_tool`、`sam2`、`hydra`、`omegaconf`、torch。现有的 `fewshot_available()` 在没有 torch 时已有提示。
- 新增构建变体 `production`（Intel）；`full` 含义不变。自检按变体选择检查项。

## 4. 用户数据位置

| 用途 | 路径 |
|---|---|
| 作业、设置、日志 | `~/Library/Application Support/lm-labeling-tool/` |
| 更新下载 | `~/Library/Caches/lm-labeling-tool/` |

绝不写入 `.app` 内部：会破坏签名，更新时也会被替换掉。

## 5. 应用内更新

Windows/Linux 的「程序层 zip」逐个替换文件，在 macOS 上会破坏 `.app` 的签名，因此 macOS **不用 zip，只用完整 dmg**：每个架构一个文件，手动安装和更新都用它。没有 CUDA 库，体积比 Windows/Linux 完整包小得多，具体数值以首次构建为准。

步骤：

1. 下载 dmg，用 `SHA256SUMS.txt` 校验（沿用现有下载代码）。
2. `hdiutil attach -nobrowse -readonly` 挂载到临时目录。
3. `ditto` 复制到当前 `.app` **同一目录**下的临时名称，保证后面的改名是原子操作。
4. 检查新包：`codesign --verify --deep --strict`，并核对 `build-info.json` 的版本。
5. 旧 `.app` 改名为备份，新 `.app` 改名就位；第二步失败则改回。
6. 用 `open -n` 启动新版本，当前进程退出。备份在新版本启动并显示窗口约 10 秒后，由后台线程删除：窗口出现之前崩溃的话，备份是用户唯一能用的程序。

不能更新的情况要给出说明，而不是静默失败：

- 直接从 dmg 或「下载」文件夹运行（App Translocation 会把程序放到只读的随机路径）：提示先拖入「应用程序」。
- 当前用户对所在目录没有写权限：提示手动下载安装。

实现细节（`labeling_tool/update/mac.py`）：

- 临时副本名为 `.LM_LabelingTool.update-new.app`（隐藏）；旧版本备份名为 `LM_LabelingTool-previous.app`（故意可见，见下）。
- 上面两种「不能更新」的情况在**下载之前**检查，不让用户白下载几百 MB。
- 换位优先用 `renamex_np(RENAME_SWAP)` 一步原子交换（APFS / HFS+），没有「两个都不在」的瞬间；卷不支持时才退回两次改名。
- 两次改名之间（微秒级）如果断电或进程被杀，安装路径上会没有程序。程序没有任何开机自启的部分，所以**启动时无法自动修复**；但新旧两份都完整留在同一文件夹，用户打开可见的 `LM_LabelingTool-previous.app`，它会把自己改回原名并从原位置重新启动。第二次改名失败且改回也失败时，仍在运行的旧进程会把这个办法告诉用户。
- 启动时 macOS 不执行 zip 更新的恢复/清理（包内不能写入），只删除旁边的备份和残留副本；删除失败不影响启动。
- 下载的 dmg 在安装结束后（无论成败）删除。

由程序自己下载的文件不带 quarantine 属性，预期更新后不会再次触发首次打开的拦截；需实机确认。

补充：

- 打包后的程序里 `urllib` 找不到系统 CA 证书（Python 在 macOS 上只读 OpenSSL 编译时的路径），启动时改用随包的 certifi（`core/certs.py`），自检会验证。
- 从备份（`…-previous.app`）运行时不自动更新，提示手动下载。
- 构建脚本用真实的系统命令做一次更新往返：更新模块把临时目录里的副本替换为 dmg 中的程序，再验证签名并自检。`/Applications` 中的权限提示只能实机确认。

## 6. 操作差异

- Qt 在 macOS 上自动把 `Ctrl+…` 快捷键映射为 `⌘`，代码不用改；界面文字在 macOS 上要显示 `⌘`。
  - 文案表不改：`labeling_tool/core/i18n/key_names.py` 在 `tr()` 里统一转换（填入文件名等数值之前），`Ctrl+S` → `⌘S`，`Ctrl+Shift+Z` → `⇧⌘Z`，`Ctrl+拖拽` → `⌘+拖拽`，`Del` → `⌫`。其他平台文字原样不变。
  - `Enter`、`Esc` 不转换。
- Mac 键盘的删除键是 `Backspace`，删除修补区域时要同时接受 `Delete` 和 `Backspace`。所有平台都接受（没有 Delete 键的笔记本同样受益）；焦点在输入框时两个键仍然只编辑文字。
- 触控板没有中键：平移用 `⌘+拖动`（即现有的 `Ctrl+拖动`）。键盘上的 Control 键在 Qt 里是 `Meta`，不触发平移；macOS 把 Control+单击当作右键，SAM 里即「排除」，与系统习惯一致，不改。
- 双指滚动等于缩放。触控板一次滑动会发出几十个小幅度事件，原来每个事件都按鼠标滚轮一格缩放，一滑就到头：现在小于一格（120）的事件按比例缩放，没有纵向位移或以横向为主的事件不缩放。鼠标滚轮每格的幅度不变。手感（含惯性滚动）由实机确认后再调整。
- 样式表里的 `monospace` 在 macOS 上不存在，追加 `Menlo`。
- 日志文件夹用 `QDesktopServices` 打开的部分不需要改。

## 7. 构建与发布

- 新增 `build-macos` 任务，矩阵：`macos-15`（arm64）、`macos-15-intel`（x86_64）。
- 各自一份锁文件：`build-lock-macos-arm64.txt`、`build-lock-macos-x86_64.txt`，版本与现有锁文件一致。
- 步骤：安装依赖 → 测试 → 构建 → 写入 build-info → ad-hoc 签名 → 自检 → 打 dmg → 挂载 dmg 后再自检 → 更新往返测试 → 上传。
- 用户实机确认后（2026-12-22）接入：`release.yml` 直接调用 `macos.yml`，资产检查从 4 个增加到 6 个，发布页表格增加 macOS 一列和 ARM64 一行。`macos.yml` 仍可单独手动运行，只出测试包。
- 已安装的 Windows/Linux 旧版本只按精确文件名查找资产，多出的 macOS 文件对它们没有影响。

## 8. 首次打开说明（写入 README）

1. 打开 dmg，把程序拖入「应用程序」。
2. 双击，出现无法验证的提示后关闭提示。
3. 系统设置 → 隐私与安全性 → 「仍要打开」，之后可正常双击。

## 9. 需要实机确认

触控板平移与缩放、韩文/中文输入法下的快捷键、Retina 显示、首次打开步骤、从测试包更新后能否直接启动。
