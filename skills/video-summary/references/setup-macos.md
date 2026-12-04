# 在 macOS 上使用视频总结 Skill

## 方式一：作为 Claude Code 插件安装（推荐）

本仓库本身就是一个 Claude Code 插件，也是自带的单插件市场（`.claude-plugin/marketplace.json`）。在终端执行：

```sh
claude plugin marketplace add "/实际路径/视频总结skill"
claude plugin install video-summary@video-summary-marketplace
```

或在 Claude Code 会话中执行 `/plugin marketplace add <路径>`，再 `/plugin install video-summary@video-summary-marketplace`。路径建议用绝对路径。插件以本地路径加载时是“原地生效”的，改动脚本或 `SKILL.md` 后，下次新对话（或 `/reload-plugins`）即可生效，不需要重新安装。

这一步会同时装好 `video-summary` Skill 和进度面板 MCP 服务（`video-summary-progress`）。仓库已提交包含服务端依赖和面板资源的 `mcp/server.mjs`，安装和运行无需 `npm ci`。如果不想要进度面板，安装后在会话里运行 `/mcp`，把 `video-summary-progress` 单独关掉即可，Skill 本身不受影响（没有面板时，脚本的进度会直接打印到终端）。

开发者修改了 `mcp/progress.mjs`、`mcp/progress.html` 或 `mcp/server.src.mjs` 后，需重新生成发布入口：

```sh
cd "/实际路径/视频总结skill/mcp"
npm ci
npm run build
```

## 方式二：作为 Codex 插件安装

本仓库也提供 Codex 插件清单（`.codex-plugin/plugin.json`）和本地插件市场（`.agents/plugins/marketplace.json`）：

```sh
codex plugin marketplace add "/实际路径/视频总结skill"
codex plugin add video-summary@video-summary-local
```

这会安装 `video-summary` Skill 和进度面板 MCP 服务。Codex 安装本地插件时会复制一份到插件缓存；修改本仓库后，需要更新或重新安装插件使改动进入缓存。开启新对话后使用。

## 方式三：手动复制 Skill（其他兼容宿主）

把 `skills/video-summary/` 整个目录放到宿主的 Agent Skills 目录，保留 `SKILL.md`、`scripts/` 和 `references/`。也可在宿主支持时直接指定 `SKILL.md` 的路径。Agent 需要能够运行本机终端并查看本地 PNG。

| 宿主 | 用户级技能位置 | 项目级技能位置 |
| --- | --- | --- |
| Codex（只装 Skill） | `~/.agents/skills/video-summary/` | `.agents/skills/video-summary/` |
| Claude Code（不走插件） | `~/.claude/skills/video-summary/` | `.claude/skills/video-summary/` |
| 其他兼容宿主 | 使用宿主文档指定的 Agent Skills 目录 | 使用宿主文档指定的 Agent Skills 目录 |

在支持显式调用技能的宿主中选中 `video-summary`，然后提交视频链接即可。目录格式遵循 [Agent Skills 规范](https://agentskills.io/specification)。安装位置见 [Codex Skills 文档](https://developers.openai.com/codex/skills/) 和 [Claude Code Skills 文档](https://code.claude.com/docs/en/skills)。

### 启用 MCP Apps 进度面板

这种方式不自动带进度面板：`mcp/` 目录在本仓库里是插件根目录下的独立文件夹（不在 `skills/video-summary/` 里面）。如果宿主支持本地 stdio MCP Apps，只需复制 `mcp/server.mjs` 这个文件，再在宿主里注册本地 stdio MCP 服务。运行需要 Node.js 20 或更新版本，但无需 npm 安装依赖。命令为 `node` 的绝对路径（运行 `command -v node` 查看），参数为复制后 `server.mjs` 的绝对路径。以直接使用本仓库文件注册到 Codex 为例：

```sh
codex mcp add video-summary-progress -- "$(command -v node)" "/实际路径/视频总结skill/mcp/server.mjs"
```

如果宿主使用 `mcpServers` JSON 手动注册，可以写成下面的形式（先把两个绝对路径换成 `command -v node` 的输出和本仓库的实际位置）。Codex 手动注册请使用上方的 `codex mcp add` 命令；仓库里的 `.mcp.json` 则由 Codex 插件清单引用：

```json
{
  "mcpServers": {
    "video-summary-progress": {
      "command": "/绝对路径/node",
      "args": ["/绝对路径/视频总结skill/mcp/server.mjs"]
    }
  }
}
```

入口文件位于仓库根目录下的 `mcp/server.mjs`，不是 `skill/mcp/server.mjs` 或 `skills/video-summary/mcp/server.mjs`。使用绝对入口路径时不需要 `cwd`；如果宿主需要指定工作目录，应填仓库根目录的绝对路径，不要填 `.`。`server.mjs` 已打包服务端依赖和面板资源，复制到其他目录后也可单独运行。

重新加载宿主的 MCP 配置后，在新对话中调用 Skill。面板每约 1.5 秒读取一次任务状态，视频和字幕准备完成或失败后停止刷新。进行中的百分比显示在对应进度条下方，完成后显示「已完成」。下载百分比按字节计算，预计总量以「约」标记。本地 Whisper 显示工具报告的转写百分比。平台字幕和未知总量的下载在拿到有效读数前显示「—」。内容总结在对话中继续，不占用面板步骤。

首次配置时，使用 `open_video_summary_progress` 的 `mode: setup` 打开依赖检查面板。将同一个绝对任务目录和返回的 `progress_id` 传给下文的 `check` 命令。每次单独检查或补装使用新的面板和 ID。

能否在对话中显示面板取决于当前宿主版本是否启用了本地 MCP Apps（Codex、支持 MCP Apps 的 VS Code Copilot Chat 均可尝试）。宿主仅能调用 MCP 工具时，仍可通过本地脚本和对话更新完成任务。 [MCP Apps 文档](https://modelcontextprotocol.io/extensions/apps/overview) · [VS Code MCP 配置](https://code.visualstudio.com/docs/agent-customization/mcp-servers)

## 安装下载和媒体处理工具

脚本需要 Python 3.9 或更新版本。若缺少 Python，可用 `brew install python`。在 Skill 目录中执行以下命令查看缺项。没有面板时，省略 `--job-dir` 和 `--progress-id`。

```sh
python3 -B scripts/video_summary.py check --job-dir "<绝对任务目录>" --progress-id "<progress_id>"
```

已有 Homebrew 且需要补装时，用新面板执行相同命令并加上 `--install required`。脚本按缺项安装 `yt-dlp` 或 `ffmpeg`。`ffmpeg` 公式同时提供 `ffprobe`，两项都缺少时共享下载进度。Homebrew 提供数字时显示当前文件的百分比，等待总量或读取缓存时显示当前状态。

若没有 Homebrew，按 [Homebrew 安装说明](https://brew.sh/) 安装，或使用 [yt-dlp 的安装方式](https://github.com/yt-dlp/yt-dlp/wiki/Installation) 和 [FFmpeg 的 macOS 下载说明](https://ffmpeg.org/download.html#build-mac)。如果 YouTube 的报错指向 JS 或 EJS，优先更新 yt-dlp，确认本机有受支持的 Deno 或 Node，并检查所用发行版是否包含 EJS。Homebrew 可用 `brew install deno`。脚本会在 Deno 缺失且发现 Node 时启用 Node。 [yt-dlp 的 EJS 安装说明](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

## 需要本地转写时安装 Whisper

用新面板执行 `check --install transcription`，并传入任务目录和新的 `progress_id`。该命令补装缺失的 Whisper CLI 或默认模型，模型下载期间显示百分比，随后校验完整性。没有面板时，同一条命令会在终端输出进度。

也可以手动安装：

```sh
brew install whisper.cpp
```

默认模型是 Whisper Large V3 Turbo `Q5_0`，约 574 MB。如果已经下载了同一个模型，可以把 `VIDEO_SUMMARY_WHISPER_MODEL` 指向现有文件。首次下载时校验 SHA-256 后再放到默认位置。 [模型文件及发布者校验值](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-large-v3-turbo-q5_0.bin)

```sh
model_dir="$HOME/Library/Caches/video-summary"
model_file="$model_dir/ggml-large-v3-turbo-q5_0.bin"
mkdir -p "$model_dir" &&
  curl -fL --retry 2 -o "$model_file.part" \
    'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin' &&
  printf '%s  %s\n' '394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2' "$model_file.part" | shasum -a 256 -c &&
  mv "$model_file.part" "$model_file"
```

再次运行 `check` 确认依赖。若是在视频下载之后安装的 Whisper，重跑 `prepare` 时沿用此前的链接和任务目录。
