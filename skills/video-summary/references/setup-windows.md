# 在 Windows 上使用视频总结 Skill

脚本本身跨平台：macOS 走 Homebrew，Windows 走 winget 与 whisper.cpp 官方预编译包。下文命令在 PowerShell / Windows 终端里执行，路径用反斜杠绝对路径。

## 环境要求

| 组件 | 要求 | 缺失时的安装方式 |
| --- | --- | --- |
| 系统 | Windows 10 1809 及以上，或 Windows 11（x64 / ARM64） | — |
| Python | 3.9 及以上 | `winget install Python.Python.3.13`，或从 [python.org](https://www.python.org/downloads/windows/) 安装并勾选 **Add python.exe to PATH** |
| winget | App Installer 提供 | Microsoft Store 搜索「应用安装程序」安装或更新 |
| Node.js | 20 及以上（**仅进度面板需要**） | `winget install OpenJS.NodeJS.LTS` |
| Deno | 可选，用于 YouTube 的 JS 挑战 | `winget install DenoLand.Deno` |

Windows 上 Python 的可执行名通常是 `python`（`python3` 可能只是 Microsoft Store 的占位符）。下文统一写 `python`；如果本机只有启动器，换成 `py -3`。

## 方式一：作为 Claude Code 插件安装（推荐）

本仓库本身就是一个 Claude Code 插件，也是自带的单插件市场（`.claude-plugin/marketplace.json`）。在终端执行：

```powershell
claude plugin marketplace add "D:\实际路径\video_summary"
claude plugin install video-summary@video-summary-marketplace
```

或在 Claude Code 会话中执行 `/plugin marketplace add <路径>`，再 `/plugin install video-summary@video-summary-marketplace`。路径建议用绝对路径并加引号。插件以本地路径加载时是“原地生效”的，改动脚本或 `SKILL.md` 后，下次新对话（或 `/reload-plugins`）即可生效，不需要重新安装。

这一步会同时装好 `video-summary` Skill 和进度面板 MCP 服务（`video-summary-progress`）。仓库已提交包含服务端依赖和面板资源的 `mcp/server.mjs`，安装和运行无需 `npm ci`。面板用 `node` 命令启动，因此需要 Node.js 在 PATH 中；如果宿主报找不到 `node`，按[方式三](#启用-mcp-apps-进度面板)改用 `node.exe` 的绝对路径注册。如果不想要进度面板，安装后在会话里运行 `/mcp`，把 `video-summary-progress` 单独关掉即可，Skill 本身不受影响（没有面板时，脚本的进度会直接打印到终端）。

开发者修改了 `mcp/progress.mjs`、`mcp/progress.html` 或 `mcp/server.src.mjs` 后，需重新生成发布入口：

```powershell
cd "D:\实际路径\video_summary\mcp"
npm ci
npm run build
```

## 方式二：作为 Codex 插件安装

本仓库也提供 Codex 插件清单（`.codex-plugin/plugin.json`）和本地插件市场（`.agents/plugins/marketplace.json`）：

```powershell
codex plugin marketplace add "D:\实际路径\video_summary"
codex plugin add video-summary@video-summary-local
```

这会安装 `video-summary` Skill 和进度面板 MCP 服务。Codex 安装本地插件时会复制一份到插件缓存；修改本仓库后，需要更新或重新安装插件使改动进入缓存。开启新对话后使用。

## 方式三：手动复制 Skill（其他兼容宿主）

把 `skills/video-summary/` 整个目录放到宿主的 Agent Skills 目录，保留 `SKILL.md`、`scripts/` 和 `references/`。也可在宿主支持时直接指定 `SKILL.md` 的路径。Agent 需要能够运行本机终端并查看本地 PNG。

| 宿主 | 用户级技能位置 | 项目级技能位置 |
| --- | --- | --- |
| Codex（只装 Skill） | `%USERPROFILE%\.agents\skills\video-summary\` | `.agents\skills\video-summary\` |
| Claude Code（不走插件） | `%USERPROFILE%\.claude\skills\video-summary\` | `.claude\skills\video-summary\` |
| 其他兼容宿主 | 使用宿主文档指定的 Agent Skills 目录 | 使用宿主文档指定的 Agent Skills 目录 |

在支持显式调用技能的宿主中选中 `video-summary`，然后提交视频链接即可。目录格式遵循 [Agent Skills 规范](https://agentskills.io/specification)。安装位置见 [Codex Skills 文档](https://developers.openai.com/codex/skills/) 和 [Claude Code Skills 文档](https://code.claude.com/docs/en/skills)。

### 启用 MCP Apps 进度面板

这种方式不自动带进度面板：`mcp/` 目录在本仓库里是插件根目录下的独立文件夹（不在 `skills/video-summary/` 里面）。如果宿主支持本地 stdio MCP Apps，只需复制 `mcp/server.mjs` 这一个文件，再在宿主里注册本地 stdio MCP 服务。运行需要 Node.js 20 或更新版本，但无需 npm 安装依赖。命令为 `node.exe` 的绝对路径（运行 `(Get-Command node).Source` 查看），参数为复制后 `server.mjs` 的绝对路径。以直接使用本仓库文件注册到 Codex 为例：

```powershell
codex mcp add video-summary-progress -- "C:\Program Files\nodejs\node.exe" "D:\实际路径\video_summary\mcp\server.mjs"
```

如果宿主使用 `mcpServers` JSON 手动注册，可以写成下面的形式（先把两个绝对路径换成本机实际位置）。Codex 手动注册请使用上方的 `codex mcp add` 命令；仓库里的 `.mcp.json` 则由 Codex 插件清单引用：

```json
{
  "mcpServers": {
    "video-summary-progress": {
      "command": "C:\\Program Files\\nodejs\\node.exe",
      "args": ["D:\\实际路径\\video_summary\\mcp\\server.mjs"]
    }
  }
}
```

入口文件位于仓库根目录下的 `mcp\server.mjs`，不是 `skill\mcp\server.mjs` 或 `skills\video-summary\mcp\server.mjs`。使用绝对入口路径时不需要 `cwd`；如果宿主需要指定工作目录，应填仓库根目录的绝对路径，不要填 `.`。`server.mjs` 已打包服务端依赖和面板资源，复制到其他目录后也可单独运行。

重新加载宿主的 MCP 配置后，在新对话中调用 Skill。面板每约 1.5 秒读取一次任务状态，视频和字幕准备完成或失败后停止刷新。进行中的百分比显示在对应进度条下方，完成后显示「已完成」。下载百分比按字节计算，预计总量以「约」标记。本地 Whisper 显示工具报告的转写百分比。平台字幕和未知总量的下载在拿到有效读数前显示「—」。内容总结在对话中继续，不占用面板步骤。

首次配置时，使用 `open_video_summary_progress` 的 `mode: setup` 打开依赖检查面板。将同一个绝对任务目录和返回的 `progress_id` 传给下文的 `check` 命令。每次单独检查或补装使用新的面板和 ID。`job_dir` 必须是 Windows 绝对路径（`C:\...`），面板和本地终端要指向同一个目录。

能否在对话中显示面板取决于当前宿主版本是否启用了本地 MCP Apps（Codex、支持 MCP Apps 的 VS Code Copilot Chat 均可尝试）。宿主仅能调用 MCP 工具时，仍可通过本地脚本和对话更新完成任务。 [MCP Apps 文档](https://modelcontextprotocol.io/extensions/apps/overview) · [VS Code MCP 配置](https://code.visualstudio.com/docs/agent-customization/mcp-servers)

## 安装下载和媒体处理工具

脚本需要 Python 3.9 或更新版本。在 Skill 目录中执行以下命令查看缺项。没有面板时，省略 `--job-dir` 和 `--progress-id`。

```powershell
python -B scripts\video_summary.py check --job-dir "<绝对任务目录>" --progress-id "<progress_id>"
```

已有 winget 且需要补装时，用新面板执行相同命令并加上 `--install required`。脚本按缺项调用 winget 安装：

| 缺项 | winget 包 ID | 说明 |
| --- | --- | --- |
| `yt-dlp` | `yt-dlp.yt-dlp` | portable 包，安装到 `%LOCALAPPDATA%\Microsoft\WinGet\Packages\` |
| `ffmpeg` / `ffprobe` | `Gyan.FFmpeg` | 一个包同时提供两个可执行文件 |

等价的手动命令：

```powershell
winget install --id yt-dlp.yt-dlp --exact --source winget --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
winget install --id Gyan.FFmpeg --exact --source winget --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
```

**PATH 不必手动刷新。** 脚本启动时会读取注册表里的用户级与系统级 PATH，并额外检索这些目录，所以刚装完的工具在当前进程里也能找到：

- `%LOCALAPPDATA%\video-summary\bin`（脚本自管的工具目录）
- `%LOCALAPPDATA%\Microsoft\WinGet\Links`（winget 的 shim）
- `%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\**\bin`
- `%ProgramFiles%\ffmpeg\bin`、`%USERPROFILE%\scoop\shims`、`C:\ProgramData\chocolatey\bin`

如果宿主进程本身的环境变量过于陈旧（例如在安装之前就已启动的终端），重开一个宿主/终端即可。

没有 winget（精简版系统、LTSC、被策略禁用）时手动安装：

- **yt-dlp**：从 [yt-dlp 发布页](https://github.com/yt-dlp/yt-dlp/releases/latest) 下载 `yt-dlp.exe`，放进 `%LOCALAPPDATA%\video-summary\bin`（脚本会自动检索该目录），或执行 `python -m pip install -U yt-dlp`。
- **FFmpeg**：从 [Gyan.dev](https://www.gyan.dev/ffmpeg/builds/) 下载构建包，解压后把其中的 `bin` 目录加入 PATH；也可以只把 `ffmpeg.exe` 和 `ffprobe.exe` 放进 `%LOCALAPPDATA%\video-summary\bin`。
- 如果 YouTube 的报错指向 JS 或 EJS，优先更新 yt-dlp（`yt-dlp -U` 或 `python -m pip install -U yt-dlp`），确认本机有受支持的 Deno 或 Node，并检查所用发行版是否包含 EJS。脚本会在 Deno 缺失且发现 Node 时启用 Node。 [yt-dlp 的 EJS 安装说明](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

## 需要本地转写时安装 Whisper

用新面板执行 `check --install transcription`，并传入任务目录和新的 `progress_id`。Windows 上这一步会：

1. 查询 GitHub API，在最近 10 个 release 中找到**带 Windows 预编译包**的那个（`v1.9.x` 这类标签发布没有资产，实际命中的是 `bXXXX` 构建标签），按架构选择 `whisper-bin-x64.zip`、`whisper-bin-win-cpu-arm64.zip` 或 `whisper-bin-Win32.zip`；
2. 下载压缩包，API 提供摘要时校验 SHA-256；
3. 把 `whisper-cli.exe` 和同目录的全部 DLL 解压到 `%LOCALAPPDATA%\video-summary\bin`（该目录已在脚本的检索范围内）；
4. 下载默认模型到 `%LOCALAPPDATA%\video-summary\models\ggml-large-v3-turbo-q5_0.bin`，并校验文件大小、文件头和 SHA-256。

没有面板时，同一条命令会在终端输出逐项进度。未认证的 GitHub API 限额是每小时 60 次/IP，频繁重试时设置 `GITHUB_TOKEN` 环境变量可提高额度。

也可以手动安装：

```powershell
$root = "$env:LOCALAPPDATA\video-summary"
New-Item -ItemType Directory -Force -Path "$root\bin", "$root\models" | Out-Null

# 1) whisper.cpp：在 https://github.com/ggml-org/whisper.cpp/releases 找到最新的 bXXXX 标签
Invoke-WebRequest -Uri "https://github.com/ggml-org/whisper.cpp/releases/download/<bXXXX>/whisper-bin-x64.zip" -OutFile "$env:TEMP\whisper.zip"
Expand-Archive -Path "$env:TEMP\whisper.zip" -DestinationPath "$env:TEMP\whisper" -Force
Copy-Item "$env:TEMP\whisper\Release\whisper-cli.exe", "$env:TEMP\whisper\Release\*.dll" -Destination "$root\bin" -Force

# 2) 模型（约 574 MB）
Invoke-WebRequest -Uri "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin" -OutFile "$root\models\ggml-large-v3-turbo-q5_0.bin"
(Get-FileHash "$root\models\ggml-large-v3-turbo-q5_0.bin" -Algorithm SHA256).Hash
# 应输出 394221709CD5AD1F40C46E6031CA61BCE88931E6E088C188294C6D5A55FFA7E2
```

`whisper-cli.exe` 必须和它依赖的 DLL 放在同一个目录，不要只拷贝 exe。

默认模型是 Whisper Large V3 Turbo `Q5_0`，约 574 MB。已经下载过同一个模型时，把环境变量 `VIDEO_SUMMARY_WHISPER_MODEL` 指向现有文件即可，`check` 会直接判定为就绪；这种情况下不要再跑 `--install transcription`（脚本只允许把模型下载到默认位置）。国内网络访问 huggingface.co 缓慢或超时时，可以用镜像 `https://hf-mirror.com/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin` 手动下载，务必自行核对上面的 SHA-256。 [模型文件及发布者校验值](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-large-v3-turbo-q5_0.bin)

再次运行 `check` 确认依赖。若是在视频下载之后安装的 Whisper，重跑 `prepare` 时沿用此前的链接和任务目录。

## Windows 特有注意事项

- **命令前缀**：用 `python`，不要用 `python3`（Store 占位符会弹出商店页面）；只有启动器时用 `py -3`。
- **路径**：所有 `--job-dir` 与 MCP 的 `job_dir` 都用绝对路径（`C:\Users\<用户名>\<标题目录>`），不要用 `~` 或相对路径；含空格时加引号。
- **交付目录名**：Windows 不允许目录名以空格或点结尾，也不允许 `CON`、`NUL`、`COM1` 等设备名，脚本会自动裁剪或加 `_` 前缀。
- **中文与编码**：脚本对子进程强制 UTF-8（`PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`），并把自身 stdout/stderr 重配为 UTF-8，GBK 控制台也能正确输出 JSON。终端仍显示乱码时执行 `chcp 65001`。
- **下载文件定位**：控制台代码页导致的路径乱码不会影响结果，脚本在解析不到 yt-dlp 报告的路径时会按输出模板回退到目录内的 `video.<扩展名>`。
- **任务目录位置**：放在本地磁盘，不要放在 OneDrive、网盘同步目录或受控文件夹（Controlled Folder Access）里，避免锁文件与同步冲突。
- **安全软件**：杀毒软件或防火墙可能拦截 `ffmpeg.exe`、`whisper-cli.exe` 以及 GitHub / Hugging Face 下载；失败时终端错误尾部会给出原因。
- **进度面板**：需要 Node.js 20 及以上且 `node` 在 PATH；否则用绝对路径注册 MCP，或不使用面板（脚本会把逐项进度打印到终端）。

## 冒烟验证

在 Skill 目录（`<skill>`）下依次执行，确认每一步都有 JSON 输出：

```powershell
python -B "<skill>\scripts\video_summary.py" check
python -B "<skill>\scripts\video_summary.py" resolve -- "<视频链接>"
python -B "<skill>\scripts\video_summary.py" prepare --job-dir "C:\Users\<用户名>\<标题目录>" -- "<视频链接>"
python -B "<skill>\scripts\video_summary.py" frame --job-dir "C:\Users\<用户名>\<标题目录>" --time '00:00:10.000'
```

`check` 的 `missing_required` 和 `missing_for_transcription` 都为空即环境就绪；`prepare` 成功后任务目录里应有 `video.<扩展名>` 和 `video.srt`；`frame` 返回 `status: candidate` 与 `path` 指向的 PNG。
