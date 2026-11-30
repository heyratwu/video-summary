---
name: video-summary
description: Summarize a single YouTube, Bilibili (B站), or other yt-dlp-supported video URL with verified screenshots, a Markdown summary, time-coded SRT subtitles, and a live progress panel when MCP Apps is available. Use for 视频总结、视频笔记、带截图的视频摘要, or when asked to extract visual highlights from a video link. Runs media tools and fallback Whisper transcription locally on macOS.
---

# 视频总结 Skill

用用户给出的单条视频链接，交付带时间戳、原视频截图和图注的 Markdown 总结。默认中文，用户指定语言时按要求写总结，字幕保留原语。

首版运行环境为 macOS，宿主需支持本地终端。核对截图时需要宿主能够查看本地图片。

## 1. 打开进度面板并获取字幕

从 Skill 所在目录定位脚本，并用宿主的本地终端执行。下文 `<skill>` 表示 `SKILL.md` 所在目录。默认在当前对话的工作目录下为每条新视频选一个独立的任务子目录，例如 `<当前对话工作目录>/video-summary-<视频ID>`，以其绝对路径替换 `<job>`。用户指定输出位置时，以指定位置为准。

开始下载前，用 `<job>` 作为 `job_dir` 调用 `open_video_summary_progress`，记录返回的 `progress_id`，再运行 `prepare`。面板会自行刷新，无需由 Agent 轮询进度工具。面板和本地终端必须能访问同一个任务目录。

```sh
python3 -B "<skill>/scripts/video_summary.py" prepare --job-dir "<job>" --progress-id "<progress_id>" -- "<视频链接>"
```

`prepare` 先逐项检查依赖，必需依赖就绪后自动切换为「下载视频」「转写字幕」「分析总结」。若准备失败，脚本会在对应步骤记录失败。若进度工具不可用，省略 `--progress-id` 继续执行。宿主无法显示面板时，在对话中提供进度更新。需要配置面板时，见 [macOS 环境配置](references/setup-macos.md#启用-mcp-apps-进度面板)。

有 `progress_id` 时，在实际完成各分析检查点后立即运行以下命令，将 `<检查点>` 依次替换为 `highlights`（要点已提炼，25%）、`visuals`（配图已核对或已确定这次仅交付文字，50%）、`draft`（`summary.md` 已写入，75%）。最终交付检查通过后再运行 `finish-progress`，将状态更新为「已完成」。

```sh
python3 -B "<skill>/scripts/video_summary.py" analysis-progress --job-dir "<job>" --progress-id "<progress_id>" --checkpoint "<检查点>"
```

首次配置或需要单独诊断环境时，先用 `job_dir: <job>` 和 `mode: setup` 调用 `open_video_summary_progress`，再执行：

```sh
python3 -B "<skill>/scripts/video_summary.py" check --job-dir "<job>" --progress-id "<progress_id>"
```

- `missing_required` 非空时，给出缺项及对应的 [安装指引](references/setup-macos.md#安装下载和媒体处理工具)。用户要求补装时，打开新的 `mode: setup` 面板，并在 `check` 命令后加上 `--install required`。检查、下载、安装和验证会用同一组步骤条显示。
- `missing_for_transcription` 非空时，仍可先下载视频并获取源字幕。只有需要本地转写且用户要求补装时，才用新面板执行 `check --install transcription`，同样传入任务目录和新的 `progress_id`。
- 没有进度面板时，直接运行 `check`，补装时仍使用相应的 `--install`，从终端查看逐项进度。

脚本按 720p、1080p、其他可用清晰度的顺序选择视频，同档优先 MP4。新下载的视频保存为 `<job>/视频总结/video.<实际扩展名>`。字幕顺序为原语人工字幕、可用的原语自动字幕、本地 Whisper。读取成功响应中的 `title`、`source_url`、`duration`、`video`、`captions`、`srt` 和 `result_dir`。如果链接是合集或未结束的直播，按报错说明所需链接。如果缺少模型或转写失败，保留任务目录。依赖补齐后，用同一条链接和同一任务目录重跑 `prepare`，已下载的视频可复用。每次重跑先打开新面板，使用新的 `progress_id`。

## 2. 用字幕定位要点，逐张核对截图

1. 通读 SRT。长视频可按时间分段读取，在汇总时合并重复信息。选出关键结论、数据、步骤或演示结果，记录每个要点由哪些字幕时间范围支持。片头、闲聊、广告和重复说明通常跳过。
2. 对有配图价值的要点，在对应字幕范围内选择代表性时间 `t`，默认取中点。时间参数可用 `HH:MM:SS.mmm`、SRT 的逗号格式或秒数。

   ```sh
   python3 -B "<skill>/scripts/video_summary.py" frame --job-dir "<job>" --time '00:01:23.500'
   ```

3. 用宿主的本地图片读取能力查看 `path` 指向的 PNG。确认它清晰呈现相关界面、数据、操作或结果。转场、黑屏、无关画面、不可读细节和重复画面需要重试。没有可查看图片的能力时，只交付文字总结并说明情况。
4. 对同一个 `--time`，依次加 `--offset 1` 和 `--offset -1` 重试。`out_of_bounds` 或 `no_frame` 可跳过。每次取得候选图后实际查看。采用第一张通过核对的图，并将其复制到 `result_dir/images/`。两次重试后仍无合适画面时，保留该文字要点及其时间范围。图注使用 `captured_timecode`，文字要点继续标注对应的字幕时间范围。

## 3. 交付图文总结

在 `result_dir` 中写入 `summary.md`。用标题、原视频链接和简要概述开头，然后按视频顺序列出关键要点。每个要点带上时间范围。把截图嵌到相关段落下，例如 `![参数设置界面](images/frame-000084520.png)`，并在图注写清画面内容与取帧时间。

在正文注明字幕来源。`platform_manual` 对应平台人工字幕，`platform_automatic` 对应平台自动字幕，`whisper_local` 对应本地 Whisper。若没有可用截图，正文简要写明原因。若完全没有可用字幕，说明处理停在何处，并提供已下载的视频路径（如有）。

交付前检查 `summary.md` 中的图片相对路径均可打开，`images/` 仅包含已采用的图，`subtitles.srt` 可读取。核对通过且有 `progress_id` 时更新面板，然后向用户提供可移动的 `视频总结/` 目录（包含 `summary.md`、`subtitles.srt`、`images/` 和下载的视频文件）以及 `video` 字段指向的本地视频链接。音频和候选截图留在 `.work/`，便于续跑。

```sh
python3 -B "<skill>/scripts/video_summary.py" finish-progress --job-dir "<job>" --progress-id "<progress_id>" --outcome complete
```

字幕就绪后，如果分析或交付检查遇到无法继续的错误，用同一命令传入 `--outcome failed`，并在对话中说明原因。
