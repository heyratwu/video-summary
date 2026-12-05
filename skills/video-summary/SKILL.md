---
name: video-summary
description: Summarize a single YouTube, Bilibili (B站), or other yt-dlp-supported video URL with verified screenshots, a Markdown summary, time-coded SRT subtitles, and a live progress panel when MCP Apps is available. Use for 视频总结、视频笔记、带截图的视频摘要, or when asked to extract visual highlights from a video link. Runs media tools and fallback Whisper transcription locally on macOS and Windows.
---

# 视频总结 Skill

用用户给出的单条视频链接，交付带时间戳、原视频截图和图注的 Markdown 总结。默认中文，用户指定语言时按要求写总结，字幕保留原语。

运行环境为 macOS 或 Windows，宿主需支持本地终端。核对截图时需要宿主能够查看本地图片。

## 1. 先检查运行环境，按需展示安装面板

从 Skill 所在目录定位脚本，并用宿主的本地终端执行。下文 `<skill>` 表示 `SKILL.md` 所在目录，`<cwd>` 表示当前对话工作目录。

**先确定命令前缀与路径写法。** macOS 用 `python3`；Windows 用 `python`（只有启动器时用 `py -3`），路径写成 `C:\...` 形式的绝对路径。下文命令里的 `python3` 在 Windows 上替换为 `python`，`/` 分隔的路径替换为 `\`。当前平台的安装指引是 `references/setup-macos.md` 或 `references/setup-windows.md`；脚本的 `check` 输出里的 `setup_guide` 字段也会给出对应文件。

**下载处理视频前必须先检查依赖环境。** `check` 不带 `--progress-id` 时只输出 JSON，不打开任何面板：

```sh
python3 -B "<skill>/scripts/video_summary.py" check
```

- `missing_required` 非空时，**才**打开依赖安装面板。这一步与具体视频无关，用 `<cwd>/.video-summary-setup` 作为 `job_dir`（隐藏的临时目录），调用 `open_video_summary_progress` 并设 `mode: setup`，记录返回的 `progress_id`，再执行下方命令安装必需依赖。面板会显示依赖检查、下载、安装、验证的实时进度，最终停留在 100%。安装后重新运行 `check` 确认已就绪。需要配置面板时，见 [macOS 环境配置](references/setup-macos.md#启用-mcp-apps-进度面板) 或 [Windows 环境配置](references/setup-windows.md#启用-mcp-apps-进度面板)。缺项及安装方式见 [macOS 安装指引](references/setup-macos.md#安装下载和媒体处理工具) 或 [Windows 安装指引](references/setup-windows.md#安装下载和媒体处理工具)。

  ```sh
  python3 -B "<skill>/scripts/video_summary.py" check --job-dir "<cwd>/.video-summary-setup" --progress-id "<progress_id>" --install required
  ```

- 只有 `missing_for_transcription` 非空时，先不打开安装面板，仍可下载视频并获取源字幕。只有确实需要本地转写且用户要求补装时，才用新的 `mode: setup` 面板执行 `check --install transcription`，同样传入 `<cwd>/.video-summary-setup` 和新的 `progress_id`。Windows 上这一步会从 whisper.cpp 发布页安装 `whisper-cli.exe` 并下载模型，说明见 [Windows 安装指引](references/setup-windows.md#需要本地转写时安装-whisper)。
- 两个列表都为空，说明环境齐全：**不要打开依赖检查与安装面板**，直接进入第 2 节。
- 没有进度面板时，省略 `--progress-id`，补装时仍使用相应的 `--install`，从终端输出查看逐项进度。
- 安装失败时，脚本的错误信息会带上当前平台的 `setup_guide` 路径，按其中的手动安装方式处理，不要反复重试同一条安装命令。

## 2. 解析标题目录、打开进度面板并获取字幕

环境就绪后，先用 `resolve` 取得视频标题和交付目录名（只读取元数据，不下载视频）：

```sh
python3 -B "<skill>/scripts/video_summary.py" resolve -- "<视频链接>"
```

响应中的 `folder` 是交付目录名：视频标题取前 20 个字符，超过长度直接截断、末尾不加省略号，特殊字符替换为 `_`。默认把 `<cwd>/<folder>` 的绝对路径作为 `<job>`；这是任务目录，也是最终交付目录。用户指定输出位置时，直接用该位置作为 `<job>`，不再追加标题目录。Windows 上 `<job>` 与传给面板的 `job_dir` 都用 `C:\...` 形式的绝对路径，含空格时加引号。

用 `<job>` 作为 `job_dir` 调用 `open_video_summary_progress`（`mode: video`），记录返回的 `progress_id`，再运行 `prepare`。面板会自行刷新，无需由 Agent 轮询进度工具。面板和本地终端必须能访问同一个任务目录。

```sh
python3 -B "<skill>/scripts/video_summary.py" prepare --job-dir "<job>" --progress-id "<progress_id>" -- "<视频链接>"
```

`prepare` 只显示「下载视频」「转写字幕」两个步骤，不再重复展示依赖检查面板。字幕准备完成后，面板自动显示「已完成」；后续内容总结由 Agent 在对话中继续。若准备失败，脚本会在对应步骤记录失败。若进度工具不可用，省略 `--progress-id` 继续执行。宿主无法显示面板时，在对话中提供进度更新。

脚本按 720p、1080p、其他可用清晰度的顺序选择视频，同档优先 MP4。下载的视频直接保存为 `<job>/video.<实际扩展名>`，字幕为 `<job>/video.srt`，截图放在 `<job>/images/`，脚本的临时状态与候选截图放在隐藏的 `<job>/.work/`。读取成功响应中的 `title`、`source_url`、`duration`、`video`、`captions`、`srt` 和 `result_dir`。如果链接是合集或未结束的直播，按报错说明所需链接。如果缺少模型或转写失败，保留任务目录。依赖补齐后，用同一条链接和同一任务目录重跑 `prepare`，已下载的视频可复用。每次重跑先打开新面板，使用新的 `progress_id`。

## 3. 用字幕定位要点，逐张核对截图

1. 通读 SRT。长视频可按时间分段读取，在汇总时合并重复信息。选出关键结论、数据、步骤或演示结果，记录每个要点由哪些字幕时间范围支持。片头、闲聊、广告和重复说明通常跳过。
2. 对有配图价值的要点，在对应字幕范围内选择代表性时间 `t`，默认取中点。时间参数可用 `HH:MM:SS.mmm`、SRT 的逗号格式或秒数。

   ```sh
   python3 -B "<skill>/scripts/video_summary.py" frame --job-dir "<job>" --time '00:01:23.500'
   ```

3. 用宿主的本地图片读取能力查看 `path` 指向的 PNG。确认它清晰呈现相关界面、数据、操作或结果。转场、黑屏、无关画面、不可读细节和重复画面需要重试。没有可查看图片的能力时，只交付文字总结并说明情况。
4. 对同一个 `--time`，依次加 `--offset 1` 和 `--offset -1` 重试。`out_of_bounds` 或 `no_frame` 可跳过。每次取得候选图后实际查看。采用第一张通过核对的图，并将其复制到 `result_dir/images/`。两次重试后仍无合适画面时，保留该文字要点及其时间范围。图注使用 `captured_timecode`，文字要点继续标注对应的字幕时间范围。

## 4. 交付图文总结

在 `result_dir` 中写入 `视频内容总结.md`，严格按下面的结构撰写：

1. 一级标题写视频标题（可加「——视频内容总结」后缀）。
2. 一级标题下用无序列表给出元信息：原视频链接、UP 主/作者（已知时）、时长。
3. **第一个二级标题固定为 `## 一. 总结`**，不得改名，也不要在它之前插入其他二级标题。标题下用一两段文字概括全片核心内容、结论和整体评价，这一节不写时间范围、不放截图。
4. 之后的章节按视频顺序组织，用二级标题（需要细分时用三级标题）。**章节标题里不出现时间范围**，标题只写序号和内容，例如 `## 二. 官方介绍与定价`、`### 案例 1：卡通鹈鹕骑自行车 SVG`。
5. **每个章节标题下的第一个 block 固定为引用块，只写该章节对应的字幕时间范围**，格式为 `> HH:MM:SS – HH:MM:SS`；引用块之后才是正文段落、要点列表和截图。三级标题同样处理：时间范围写在自己标题下的第一个引用块里，不写进标题。

   ```markdown
   ## 一、官方介绍与定价

   > 00:00:00 – 00:01:09

   官方数据显示 M4 拥有 2.7 万亿总参数……
   ```

6. 按视频顺序列出关键要点，每个要点归属到上面某个章节的时间范围内。把截图嵌到相关段落下，例如 `![参数设置界面](images/frame-000084520.png)`，并在图注写清画面内容与取帧时间（图注仍用 `captured_timecode`，如「取帧 00:00:17」）。

在正文注明字幕来源。`platform_manual` 对应平台人工字幕，`platform_automatic` 对应平台自动字幕，`whisper_local` 对应本地 Whisper。若没有可用截图，正文简要写明原因。若完全没有可用字幕，说明处理停在何处，并提供已下载的视频路径（如有）。

交付前检查 `视频内容总结.md`：图片相对路径均可打开，`images/` 仅包含已采用的图，`video.srt` 可读取；结构符合第 4 节要求——第一个二级标题是 `## 总结`、全文没有「一句话概述」、所有章节标题都不含时间范围、每个章节标题下第一个 block 是时间范围引用块。核对通过后向用户提供 `result_dir` 指向的可移动目录（包含 `视频内容总结.md`、`video.srt`、`images/` 和下载的视频文件）以及 `video` 字段指向的本地视频链接。音频和候选截图留在 `.work/`，便于续跑。字幕就绪后，如果分析或交付检查遇到无法继续的错误，在对话中说明原因。
