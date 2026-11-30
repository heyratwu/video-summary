# 在 macOS 上使用视频总结 Skill

## 将同一份 Skill 放到 Agent 的技能目录

把 `video-summary/` 整个目录放到宿主的 Agent Skills 目录，保留 `SKILL.md`、`scripts/` 和 `references/`。也可在宿主支持时直接指定 `SKILL.md` 的路径。Agent 需要能够运行本机终端并查看本地 PNG。

| 宿主 | 用户级技能位置 | 项目级技能位置 |
| --- | --- | --- |
| Codex | `~/.agents/skills/video-summary/` | `.agents/skills/video-summary/` |
| Claude Code | `~/.claude/skills/video-summary/` | `.claude/skills/video-summary/` |
| 其他兼容宿主 | 使用宿主文档指定的 Agent Skills 目录 | 使用宿主文档指定的 Agent Skills 目录 |

在支持显式调用技能的宿主中选中 `video-summary`，然后提交视频链接即可。目录格式遵循 [Agent Skills 规范](https://agentskills.io/specification)。安装位置见 [Codex Skills 文档](https://developers.openai.com/codex/skills/) 和 [Claude Code Skills 文档](https://code.claude.com/docs/en/skills)。

## 安装下载和媒体处理工具

脚本需要 Python 3.9 或更新版本。若缺少 Python，可用 `brew install python`。首次运行时执行 `python3 -B scripts/video_summary.py check` 查看缺项。已有 Homebrew 时按缺项安装对应公式。`ffmpeg` 公式同时提供 `ffprobe`。

```sh
brew install yt-dlp ffmpeg
```

若没有 Homebrew，按 [Homebrew 安装说明](https://brew.sh/) 安装，或使用 [yt-dlp 的安装方式](https://github.com/yt-dlp/yt-dlp/wiki/Installation) 和 [FFmpeg 的 macOS 下载说明](https://ffmpeg.org/download.html#build-mac)。如果 YouTube 的报错指向 JS 或 EJS，优先更新 yt-dlp，确认本机有受支持的 Deno 或 Node，并检查所用发行版是否包含 EJS。Homebrew 可用 `brew install deno`。脚本会在 Deno 缺失且发现 Node 时启用 Node。 [yt-dlp 的 EJS 安装说明](https://github.com/yt-dlp/yt-dlp/wiki/EJS)

## 需要本地转写时安装 Whisper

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
