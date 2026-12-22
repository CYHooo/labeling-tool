# 发布流程

**所有检测都在本地完成，CI 只负责构建和发布。**

以前每一轮 CI 需要 18–25 分钟，检测失败就要修复后再跑一轮，一个小版本常常要花几个小时。
现在 CI 只在推送版本 tag 时运行，也就是只做发布这一件事。

## 一次性准备（Windows）

需要 Python **3.12.10** 和 Inno Setup 6。构建目录请放在本地磁盘上：4 GB 的构建产物放在网络盘上会很慢。

```powershell
& "C:\Program Files\Python312\python.exe" -m venv C:\lt\venv   # 必须是全新 venv
$env:SAM2_BUILD_CUDA = "0"
# sam2 的仓库里有符号链接，不开启的话 git 只会写出 30 字节的占位文件
$env:GIT_CONFIG_COUNT = "1"; $env:GIT_CONFIG_KEY_0 = "core.symlinks"; $env:GIT_CONFIG_VALUE_0 = "true"
$pip = "C:\lt\venv\Scripts\pip.exe"
& $pip install -c packaging/build-constraints.txt -c packaging/build-lock.txt -r requirements-dev.txt "pyinstaller==6.22.3"
& $pip install -c packaging/build-constraints.txt -c packaging/build-lock.txt "torch==2.5.1" "torchvision==0.20.1" --index-url https://download.pytorch.org/whl/cu124
& $pip install -c packaging/build-constraints.txt -c packaging/build-lock.txt --no-build-isolation "git+https://github.com/facebookresearch/sam2.git@2b90b9f5ceec907a1c18123530e92e794ad901a4"
```

venv 里不能有多余的包：PyInstaller 会把它们一起打包进去，runtime id 就会变。

## 发布产物

每个 Release 只有这些文件（用户手动下载时每个平台只需要一个）：

| 文件 | 大小 | 用途 |
|---|---|---|
| `LM_LabelingTool-Setup-v<版本>.exe` | 约 1.5 GB | Windows 手动下载；运行时变化时的完整更新 |
| `lm-labeling-tool_<版本>_amd64.deb` | 约 1.8 GB（`xz -9`） | Linux 手动下载；运行时变化时的完整更新 |
| `update-v<版本>-<runtime id>-windows.zip` | 约 1–2 MB | Windows 增量更新（仅应用层，程序自动下载） |
| `update-v<版本>-<runtime id>-linux.zip` | 约 1–2 MB | Linux 增量更新（仅应用层，程序自动下载） |
| `LM_LabelingTool-v<版本>-macos-arm64.dmg` | 约 260 MB | macOS（Apple Silicon）手动下载和应用内更新 |
| `LM_LabelingTool-v<版本>-macos-x86_64.dmg` | 约 200 MB | macOS（Intel，不含 Few-shot）手动下载和应用内更新 |
| `SHA256SUMS.txt` | 很小 | 以上六个文件的校验码 |
| Source code (zip / tar.gz) | — | GitHub 自动生成，无法关闭 |

发布前门槛：六个文件与 `SHA256SUMS.txt` 必须齐全且校验码对应，否则不发布。

## 发布步骤

1. **本地完整验证**（Windows 约 15 分钟）：

   ```powershell
   powershell -File packaging\ci\local-build.ps1 -Venv C:\lt\venv
   ```

   依次运行：测试套件 → PyInstaller 构建 → 自检与启动冒烟测试 → 分层并计算 runtime id → 编译 Setup
   → 安装冒烟测试（安装刚构建的 Setup，再用同一次构建的 update zip 执行真实的应用内更新，确认版本
   已更新、自检通过，然后卸载）。

   安装冒烟测试使用独立的测试 AppId（`/DMyTestInstall=1`），不会影响本机正式安装的程序。
   只修改了部分内容时，可以只跑相关步骤，例如 `-Steps tests` 或 `-Steps build,selftest,layers`。
   Linux 侧见下面「本地完整验证（Linux）」。

2. **记下输出的 `runtime id`。** 与上一个版本的 `update-v<版本>-<runtime id>-windows.zip` 资产名对比：
   - **相同**：已安装的用户只下载约 1–2 MB 的 zip，由程序自己完成替换。
   - **不同**：用户需要下载完整安装包。只有升级依赖（修改了 `build-lock.txt`）、更换 Python 或调整 spec
     中的运行时配置时，才应该出现这种情况。如果你没有做这些改动 id 却变了，**先别发布**，用
     `diag\runtime-manifest-*.txt` 对比找出原因。

3. **写韩语的 annotated tag 注释。** Release 页面的“更新内容”直接取自 tag 注释，
   而且是韩语用户看的，所以**注释必须是韩语**。CI 的 `build-linux` job 里的 Version 步骤会检查：
   注释里含汉字，或没有任何韩文字母，都会直接失败。

   ```bash
   git tag -a v0.2.0   # 编辑器里写韩语说明；或 git tag -a v0.2.0 -m "<韩语说明>"
   ```

   不要用 `git tag v0.2.0`（轻量 tag 没有注释）。

   **写法**：按韩语更新日志的通用写法，条目用名词形结尾，不用 `~습니다`：
   `- 릴리스 페이지 간소화`、`- ~ 기능 추가`、`- ~ 오류 수정`。标题自己写（如 `## 주요 변경 사항`）。
   注释里的 `#` 开头的行会被 git 默认删掉，打 tag 时用 `git tag -a v0.2.0 --cleanup=whitespace -F notes.txt`。

4. **先演练一次。** 手动运行工作流，用发布级压缩和资产大小上限检查把整条流水线跑一遍，但不发布：

   ```bash
   gh workflow run release.yml -f release_compression=true
   ```

   演练只上传构建产物，不创建 Release（见下面「CI 的手动运行」）。绿了再进入下一步。

5. **推送 tag。** 版本号只来自 tag（写入 `build-info.json`），代码里不需要改：

   ```bash
   git push origin v0.2.0
   ```

   CI 流程：安装依赖（有 pip 缓存）→ 构建 → 自检 → 编译 Setup / 打 deb → 生成 update zip 与
   `SHA256SUMS.txt` → 校验产物齐全 → 发布到 GitHub Release。

   - **Windows**：上一个 Release 的 `update-...-windows.zip` 带有相同的 runtime id 时，直接复用上一版的
     Setup（`packaging/reuse_full.py`，先按它原来的校验和验证，再以本版本的文件名重新发布），省去重新压缩。
     新用户装上的是上一版的代码，第一次启动时会自动收到约 1–2 MB 的 zip 更新。运行时变了则重新构建完整包。
   - **Linux**：runtime id 相同时同样复用上一版的 deb（`packaging/reuse_deb.py`）：按原校验和验证后，
     只改写 control 里的 Version，约 1.7 GB 的数据成员原样复制（不到 1 秒），省去 `xz -9` 的约 16 分钟。
     当前代码写出的 control（Depends、维护脚本、`.desktop`/图标指纹 `X-LT-Extras-SHA256`）与旧包除
     Version 外不完全一致时（例如改了依赖或图标），自动改为完整构建。复用时跳过桌面容器依赖检查和
     24.04 交叉验证（旧包已通过），保留 runner 上的安装 + selftest 与 zip 往返（验证旧程序升级到新版本）。
     完整构建时 Linux job 约 28 分钟，复用时约 10–12 分钟。v0.2.1 及以前的 deb 没有指纹字段，
     所以引入复用后的第一个版本仍会完整构建一次。新安装的用户先装上一版代码，首次启动时的 zip 更新
     需要输入一次密码（pkexec，zip 以 root 应用），这一点与 Windows 不同。改变 deb 在 `/opt` 之外安装
     哪些文件时（新文件、新路径），要把 `deb.py` 的 `LAYOUT_REVISION` 加 1，否则旧包会被错误地复用。

6. **核对 CI 日志中的 `runtime id` 与第 2 步是否一致。** 本地与 CI 使用同一份锁文件和同一个 Python，
   结果应当完全相同。

### Release 页面

页面正文由 `packaging/release_notes.py` 自动生成，全部为韩语：

1. 顶部是下载表格（Windows 的 EXE、Ubuntu 的 deb、macOS 两个 dmg 的直链）；
2. 下面是 tag 注释正文，位于 `<!-- notes:start -->` 与 `<!-- notes:end -->` 之间
   （标题由注释自己写，例如 `## 주요 변경 사항`；生成器不再另加标题，也不再附文件说明）；
3. 最下面是 GitHub 自动列出的 Assets。

应用内的更新弹窗只显示 `notes:start` 与 `notes:end` 之间的内容，所以表格不会出现在弹窗里。

## 更新是怎么到达用户手里的

- **检查时机**：启动时一次，运行中每 4 小时一次；失败静默，被用户跳过的版本不再提示。
- **只改了代码**（runtime id 与本机相同）：程序在后台下载 update zip 并校验 SHA256，重启时由程序自己
  应用——Windows 的安装目录用户可写，无需提权；Linux 通过 `pkexec` 弹一次密码框。替换过程有日志与
  备份，替换失败会立即还原，旧版本继续可用。
- **中途断电或崩溃**：Windows 在**下次启动**时按日志自动还原。Linux 上程序以普通用户启动，
  动不了 root 所有的 `/opt`，所以**启动时不会还原**；还原发生在**下一次应用更新**（以 root 运行）时，
  或者重新 `sudo dpkg -i` 安装 deb。
- **旧版本的备份**（`.update-backup/`）：Windows 在下次启动时删除；Linux 在下一次应用更新时删除。
- **运行时变了**（torch / CUDA / 模型）：弹窗提示完整包的大小，**不经用户同意不会下载**。

## 为什么本地和 CI 的结果会一致

runtime id 是对运行时层每个文件的「路径 + 大小」做哈希。以下三项保证它只在运行时真正变化时才改变：

- **`packaging/build-lock.txt`** 固定了全部依赖的版本，包括传递依赖。上游发布新版本不会影响构建。
- **全新的 venv**：CI 不使用 runner 自带的 Python，因为那里预装的 `filelock`、`packaging` 等包的版本
  会随 runner 镜像变化。
- **git 展开符号链接**（`core.symlinks=true`）：sam2 的仓库里有几个 yaml 是符号链接。
  没开启时 git 只写出占位文件，构建能通过，但 runtime id 会和 CI 不一样。`local-build.ps1` 会检查这一点。
- **排除构建机的系统 DLL**：PyInstaller 从构建机的 Windows 或 SDK 里收集的 `api-ms-win-*`、
  `ucrtbase`、`vcruntime140*`、`msvcp140*` 不计入 id（文件本身照常发布）。GitHub 每周更新 runner 镜像，
  这些 DLL 的大小会随之改变。
- **Linux 在固定的构建镜像里构建**（`packaging/linux/builder.Dockerfile`）：PyInstaller 会把构建机的
  OpenSSL、X11/xcb、glib 等系统库打包进运行时层。以前在 GitHub runner 上直接构建，runner 每次镜像
  更新这些库就变：v0.2.2 → v0.2.3 只因 `libssl.so.3` 打了安全补丁，runtime id 就变了，所有 Linux 用户
  都被迫下载 1.7 GB 的完整包。现在镜像锁定了三样东西：基础镜像 digest、apt 快照日期
  （`snapshot.ubuntu.com`）、Python 3.12.10 安装包（核对 SHA-256）。CI 与 `local-build.sh` 使用同一个
  镜像和同一个脚本 `packaging/ci/linux-build.sh`。

## 升级 Linux 系统库（构建镜像）

系统库的安全补丁不会自动进入安装包，需要**有计划地**升级：修改 `builder.Dockerfile` 里的
`SNAPSHOT` 日期（必要时连同基础镜像 digest），这一版的 Linux runtime id 会变，已安装用户收到一次
完整更新。建议每季度一次，或在 OpenSSL 等出现重要安全问题时。改完先跑一遍本地完整验证（Linux）。

同样会改变 Linux runtime id 的还有：`PYTHON_URL` / `PYTHON_SHA256`、镜像里的 apt 包列表，以及经
`COPY` 进镜像的 `deb.py`（`RUNTIME_DEPENDS` / `BUNDLED_LIBS`）和 `layers.py`。改这些时也按“计划内的运行时变更”对待。
镜像里所有 apt 包都只从快照安装，从不访问实时仓库（证书也从快照装），所以镜像缓存失效后重建，结果仍然相同。

### 构建镜像预先在 main 上准备好（不在发布时搭建）

打 tag 时 CI **不再构建**这个镜像：`.github/workflows/builder.yml` 在 `main` 上预先构建好镜像并推送到
GHCR（`ghcr.io/cyhooo/lt-linux-builder:<哈希>`），发布时 `release.yml` 直接 `docker pull`。

- **镜像标识：** 哈希由 `packaging/ci/builder-image-ref.sh` 计算，内容是 `builder.Dockerfile` 加上它
  `COPY` 进镜像的所有文件（`deb.py`、`layers.py`）。这些文件不变，镜像就一直复用；改了其中任何一个，
  推到 `main` 后 builder 工作流会构建新镜像（已存在的哈希不会重复构建）。
- **pip 缓存：** builder 工作流同时在 `main` 上预热构建用的 pip 缓存（只安装依赖，`LT_INSTALL_ONLY=1`），
  key 与 `release.yml` 完全一致（有测试检查）。在 tag 上写的缓存，下一个 tag 读不到；在 `main` 上写的
  缓存所有 tag 都能读到。
- **触发：** 推送到 `main` 且改动了镜像或依赖相关文件时自动运行；每周一定时运行一次，防止 pip 缓存
  7 天未使用被 GitHub 清除；也可以手动运行（`gh workflow run builder.yml`）。
- **兜底：** 发布时如果找不到对应镜像（例如改了 Dockerfile 后还没在 `main` 上跑过 builder），
  `release.yml` 会照旧现场构建，并推送到 GHCR 供下次使用，同时在日志里给出警告。
  所以**改了 `builder.Dockerfile` / `deb.py` / `layers.py` 或锁文件后，先确认 builder 工作流在 `main` 上
  跑绿，再打 tag。**
- **原因：** v0.2.23 发布时 snapshot.ubuntu.com 出现故障（大量 500/503），现场构建镜像连续失败 4 次。
  镜像里的 apt 现在也会自动重试失败的下载（`/etc/apt/apt.conf.d/80-retries`），但不依赖发布当时快照服务可用才是根本解决。

## 升级依赖

修改 `build-lock.txt` 就是修改运行时层，下一个版本一定是完整安装。按以下步骤重新生成：

1. 新建一个全新的 venv，用 `build-constraints.txt` 安装依赖（这次**不要**带 `build-lock.txt`）。
2. 运行 `pip freeze`，去掉 `SAM-2 @ git+...` 这一行后写回 `build-lock.txt`，保留文件开头的注释。
3. 本地完整验证一遍。

## Linux（.deb）发布

Windows 和 Linux 由**同一个 tag** 从同一个工作流（`release.yml`）构建发布，产物见上面的表格：
Linux 只有一个 deb 和一个 update zip。

### 本地完整验证（Linux）

和 Windows 侧的 `local-build.ps1` 对等：`packaging/ci/local-build.sh` 把本应在 CI 里才能发现的
问题提前到本地，跑一轮约十几分钟并下载数 GB，而不是推 tag 等 18–25 分钟的 CI。**必须在容器里跑**
——开发机是 Ubuntu 24.04（glibc 2.39），发布目标是 22.04（glibc 2.35），glibc 只能向前兼容，宿主机
上直接构建的产物不能代表发布物。脚本检测到不在容器里会直接报错退出，不会误跑。

```bash
docker build -f packaging/linux/builder.Dockerfile -t lt-linux-builder .
docker run --rm -v "$PWD:/repo" -v /var/run/docker.sock:/var/run/docker.sock \
  -e HOST_REPO_ROOT="$PWD" --tmpfs /repo/.venv -w /repo \
  lt-linux-builder bash packaging/ci/local-build.sh
```

`lt-linux-builder` 就是 CI 构建 Linux 版所用的固定镜像（见上面「为什么本地和 CI 的结果会一致」），
所以本地算出的 runtime id 与 CI 相同。脚本检测到不在这个镜像里会直接报错。

- `-v /var/run/docker.sock:/var/run/docker.sock` + `-e HOST_REPO_ROOT="$PWD"`：`smoke` 步骤会再拉起
  全新的旁路容器（sibling container，借宿主机自己的 dockerd，不是嵌套 docker-in-docker）去验证 22.04
  和 24.04 的桌面环境。旁路容器的 `-v` 挂载源必须是宿主机上的真实路径，而不是这个容器自己看到的
  `/repo`——dockerd 跑在宿主机上，会按宿主机的文件系统解析挂载源，`HOST_REPO_ROOT` 就是用来传这个
  真实路径的。
- `--tmpfs /repo/.venv`：如果你自己的开发目录下已经有 `.venv`（常见），直接整个仓库挂载进容器会把
  它带进去。`run.sh` 的启动脚本会优先用 `.venv/bin/python`，但那个符号链接通常指向宿主机的绝对路径
  （如 `/usr/bin/python3`），在容器里会解析成一个完全不同、没装任何依赖的解释器。用 `--tmpfs` 盖住它
  即可，不需要也不应该在容器里直接修改宿主机的 `.venv`。

依赖安装、PyInstaller 构建、自检和分层由 `packaging/ci/linux-build.sh` 完成——就是 CI 在同一个镜像里
运行的那个脚本，所以本地验证的环境和 CI 一致。

六个步骤，和 `local-build.ps1` 对应，可以用 `--steps` 只跑一部分（例如 `--steps build,layers`）：

| 步骤 | 内容 |
|---|---|
| `tests` | 仓库权威测试命令：`pytest tests labeling_tool/tests annotation_tool/tests` |
| `build` | 运行 `linux-build.sh`：安装锁定的依赖 → PyInstaller → `--selftest=full`（`xvfb-run`）→ 打印 runtime id、校验应用层体积护栏（>20 MB 即失败） |
| `selftest`、`layers` | 已包含在 `build` 里，保留名字只为与 `local-build.ps1` 对应；不和 `build` 一起指定时会报错 |
| `deb` | `packaging/deb.py build`，默认快速压缩，产出单个 deb 和 update zip |
| `smoke` | 与 CI 一致：22.04 桌面环境可用性、安装 + selftest、更新往返（用同一次构建的 zip 执行真实的 `--apply-update`）、24.04 交叉验证 |

`build` 步骤打印出的 runtime id，和 Windows 的 runtime id 一样，发布前要记下来和上一个 release 的
资产名核对（见下面「核对 CI 日志中的 Linux runtime id」）——**但这是两个平台各自独立的 runtime id**，
Windows 和 Linux 的运行时层文件列表本来就不同，两者之间不需要也不可能相等，只需要分别对比同一
平台前后两次构建。

每一处会调用被测程序、`dpkg` 或拉起容器的地方都包了超时（`bounded`，对应 Windows 侧
`bounded.ps1` 的 `Invoke-Bounded`）——这个项目被挂起坑过（`installer.iss` 里一个 `MsgBox` 曾让
CI 挂了 96 分钟），超时会清楚报出是哪一步、等了多久，而不是无限挂起。

`smoke` 步骤与 CI 的 `build-linux` 安装检查逐项对应（本地先跑绿，CI 再按同样的逻辑复核）：

1. **22.04 桌面可用性**：全新的 `ubuntu:22.04` + `ubuntu-desktop-minimal`，只做 `dpkg -i`。
   一台普通桌面本来就应该具备 deb 声明的全部依赖；需要 `apt-get install -f` 就说明普通用户也装不上。
2. **安装 + selftest**：在外层容器里 `dpkg -i` 刚构建的 deb，再无头（`xvfb-run`）运行已安装程序的
   `--selftest=full`。
3. **更新往返**：删掉一个已安装的应用层文件，让已安装的程序用**同一次构建**的 update zip 执行真实的
   `--apply-update`，确认文件已恢复、`.update-journal` 已清除，并且 selftest 仍然通过。
4. **24.04 交叉验证**：全新的 `ubuntu:24.04` 桌面容器里安装并跑 selftest，证明“在 22.04 上构建、
   同时跑在两个版本上”不只是一个假设（后台启动，与第 1 步并行）。

这几步里的 `dpkg -i` 都**不允许**跟 `apt-get install -f`：需要它就说明 `packaging/deb.py` 里
`RUNTIME_DEPENDS` 遗漏了某个依赖，应该作为 bug 报告。

### 手动安装与卸载

```bash
sudo dpkg -i lm-labeling-tool_<版本>_amd64.deb
sudo apt purge lm-labeling-tool
```

安装只需这一个包，正常情况下一次成功。

**从旧的两个 deb 迁移**：装过旧版（`lm-labeling-tool` + `lm-labeling-tool-runtime` 两个包）的机器，
先把两个包都卸掉，再安装新的单个 deb：

```bash
sudo apt purge lm-labeling-tool lm-labeling-tool-runtime
sudo dpkg -i lm-labeling-tool_<版本>_amd64.deb
```

卸载（`purge`）会删除整个 `/opt/lm-labeling-tool`
（应用内更新绕过了 dpkg，`postrm` 负责清掉这些文件；`preinst` 在完整安装前清理应用层目录，避免残留）；
用户数据 `~/.local/share/lm-labeling-tool/` 会保留。

### 核对 CI 日志中的 Linux runtime id

`build-linux` job 的「Build, selftest and stage the app in the pinned image」步骤会打印
`runtime id: r<8位hex>`。它与 Windows 侧的 runtime id 相互独立（两个平台的运行时层文件列表本来
就不同），不需要跨平台一致，只需要**同一平台**前后两次构建在运行时未变时保持一致。

### 两份锁文件

`packaging/build-lock.txt`（Windows）和 `packaging/build-lock-linux.txt`（Linux）各自独立锁定依赖，
只影响对应平台的 runtime id。已安装用户在运行时未变的平台上收到约 1–2 MB 的 zip，运行时变了的平台
则收到完整包的提示。两个平台共用一个 tag，发布节奏是绑在一起的。

## macOS 构建

`.github/workflows/macos.yml` 构建两个 dmg，本身**不发布任何东西**。`release.yml` 把它作为 `build-macos` 任务调用，
所以正式包和测试包走的是同一套步骤；三个平台全部成功才会发布。

| 架构 | Runner | 变体 | 锁文件 | 产物 |
|---|---|---|---|---|
| Apple Silicon | `macos-15` | `full`（含 Few-shot，CPU 推理） | `packaging/build-lock-macos-arm64.txt` | `LM_LabelingTool-v<版本>-macos-arm64.dmg` |
| Intel | `macos-15-intel` | `production`（不含 Few-shot） | `packaging/build-lock-macos-x86_64.txt` | `LM_LabelingTool-v<版本>-macos-x86_64.dmg` |

### 怎么运行

- 打版本 tag（或手动运行 `release`）时自动运行。tag 构建使用正式版本号。
- 只要测试包时手动运行：Actions 页面选择 `macos` → Run workflow，或 `gh workflow run macos.yml --ref <分支>`。
  版本号是 `dev-<commit 前 7 位>`，程序把它当作开发版本，不会检查更新。
- `macos-arm64` 等了 15 分钟后显示 cancelled，提示 “not acquired by Runner”：GitHub 没有空闲的机器，与代码无关。
  用 `gh run rerun <run id> --failed` 只重跑失败的任务；在此之前不会发布。

运行结束后，在该次运行页面底部的 Artifacts 里有两类文件：

- `LM_LabelingTool-macos-<架构>-dev-<sha>`：dmg 和 `SHA256SUMS.txt`。
- `macos-diag-macos-<架构>-dev-<sha>`：测试日志、已安装的包列表、二进制检查结果、启动日志，以及登录界面的截图
  `sign-in-macos-<架构>.png`（runner 没有屏幕会话时没有截图）。

### 构建脚本做了什么

所有步骤都在 `packaging/ci/macos-build.sh` 里，CI 只是调用它。在自己的 Mac 上也是同一条命令
（需要 Python 3.12 和 Xcode 命令行工具）：

```bash
LT_VERSION=dev-local LT_COMMIT=local bash packaging/ci/macos-build.sh
```

1. 新建 venv。先按锁文件把所有包下载成 **macOS 13 可用的 wheel**，再只从这个目录安装。原因：macOS 15 上的
   pip 会优先选最新的 wheel（scipy 1.17.1 有一个要求 macOS 14 的版本），装进去之后程序在 macOS 13 上就起不来了。
2. 测试套件（后台）和 PyInstaller 同时运行。
3. 把 `build-info.json` 写入 `Contents/Resources`，**然后**做 ad-hoc 签名并验证。签名之后包内任何文件都不能再改。
4. 对签名后的 `.app` 运行自检（arm64 是 `--selftest=full`，Intel 是 `--selftest=production`），同时生成 dmg，
   并用 `packaging/macho_audit.py` 检查包内每个二进制的架构和最低系统版本。
5. 只读挂载 dmg，对里面的副本再验证签名、再自检，并用真实窗口启动一次（自检用的是 offscreen，不会加载
   macOS 的窗口插件）。
6. 用程序自己的更新模块，把临时目录里的一份副本替换成 dmg 里的程序，再验证签名并自检。
7. 生成 `SHA256SUMS.txt`。

决定安装包能不能用的步骤（安装依赖、构建、签名、自检、dmg）失败会立即停止。测试套件、二进制检查、
启动检查失败时**仍然会生成 dmg**，在最后的 Summary 里列出并让这次运行标红——所以运行是红色时，先看构建步骤
末尾的 Summary，dmg 可能仍然值得拿到实机上试。所有等待都有上限，不会无声地挂到 job 超时。

### 签名与首次打开

没有 Apple Developer 账号，所以只有 ad-hoc 签名、没有公证。用户第一次打开时需要到
「系统设置 → 隐私与安全性」点击「仍要打开」，步骤写在三份 README 的 macOS 一节里。

### 锁文件与升级依赖

两份 macOS 锁文件的版本必须与 `build-lock-linux.txt` 一致，只去掉 macOS 上不存在的包（CUDA 运行库、triton），
Intel 的那份再去掉 Few-shot 相关的包，另外加上 PyInstaller 在 macOS 上才需要的 `macholib`。
`packaging/lock_parity.py` 的 `compare_macos()` 和 `labeling_tool/tests/test_lock_parity.py` 会检查这一点，
所以升级依赖时三份文件要一起改。改完后确认每个版本在 macOS 上有可用的文件：

```bash
pip download --no-deps --only-binary=:all: --python-version 3.12 \
    --platform macosx_13_0_arm64 -d /tmp/wheels-arm64 -r packaging/build-lock-macos-arm64.txt
```

（`antlr4-python3-runtime` 和 `iopath` 只有源码包，这条命令会在它们那里报错；去掉 `--only-binary=:all:`
就是构建脚本实际使用的命令。Intel 把 `arm64` 换成 `x86_64`。）

### 图标

`labeling_tool/resources/icon.icns` 由 `packaging/make_icon.py` 生成并提交到仓库（Pillow 在 Linux 上就能写 ICNS）。
修改图标后重新运行该脚本，`.ico`、`.png` 和 `.icns` 会一起更新。

## CI 的手动运行

在 Actions 页面（或 `gh workflow run release.yml`）手动运行 `release`，Windows 和 Linux 默认用快速压缩构建（macOS 总是一样），
只上传构建产物、不发布。勾选 `release_compression`（命令行 `-f release_compression=true`）后，会像真正的
发布那样使用发布级压缩并强制检查资产大小上限——仍然不发布。**打 tag 之前先这样演练一次。**
