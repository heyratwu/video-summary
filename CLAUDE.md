# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

This repo is a Claude Code plugin (it is also its own single-plugin marketplace, via `.claude-plugin/marketplace.json`). It ships one skill, [video-summary](skills/video-summary/SKILL.md), that an Agent host (Claude Code as a plugin, or Codex/other hosts via a manual Skill copy) loads and executes locally on macOS. Given one YouTube/Bilibili/yt-dlp-supported video URL, it downloads the video, obtains time-coded subtitles (platform captions or local Whisper transcription), has the Agent pick key points from the subtitles, extracts and visually verifies candidate screenshots with FFmpeg, and delivers `summary.md` + `images/` + `subtitles.srt`.

The product requirements are in [需求文档.md](需求文档.md) (Chinese) — read it for the "why" behind behavior in the scripts. The skill's own instructions to the Agent are in [skills/video-summary/SKILL.md](skills/video-summary/SKILL.md); treat that file as the authoritative spec for runtime behavior, since it is what actually gets fed to an Agent host.

## Architecture

Four cooperating pieces:

1. **`skills/video-summary/scripts/video_summary.py` + `scripts/subtitles.py`** — the only code that touches `yt-dlp`, `ffmpeg`/`ffprobe`, and `whisper-cli`. Invoked as a CLI with subcommands (`check`, `prepare`, `frame`, `analysis-progress`, `finish-progress`). The Agent never calls yt-dlp/ffmpeg directly — it shells out to this script and reads the JSON it prints on stdout.
2. **`mcp/`** — an optional local stdio MCP server (`server.mjs`, built from `progress.mjs` via esbuild into the committed `dist/progress.js`) implementing MCP Apps. It renders a live HTML progress panel (`progress.html`) that polls `.work/progress-<id>/state.json` on disk — the same file the Python script writes to. The MCP server and the script communicate only through that JSON file, never directly. It now lives at the plugin root (sibling of `skills/`), not nested inside the skill, so it can be registered or disabled independently of the skill itself; `.claude-plugin/plugin.json` declares it under `mcpServers` using `${CLAUDE_PLUGIN_ROOT}` so it resolves regardless of install location. Claude Code does not run `npm install`/build steps for plugins loaded in place from a local-path marketplace, so `dist/progress.js` must stay committed — rebuild it manually (`cd mcp && npm ci && npm run build`) after editing `progress.mjs`.
3. **`SKILL.md`** — the orchestration logic lives here, not in code. It tells the Agent exactly which CLI commands to run, in which order, with which arguments, and how to interpret the JSON results (pick a point in time, call `frame`, view the PNG, decide pass/retry/give up). Changing workflow behavior often means editing `SKILL.md`'s prose, not just the Python.
4. **`.claude-plugin/plugin.json` + `.claude-plugin/marketplace.json`** — the plugin manifest (name, description, the inline `mcpServers` entry) and a self-hosted marketplace listing (`source: "./"`) so the repo can be installed with `claude plugin marketplace add <this dir>` followed by `claude plugin install video-summary@video-summary-marketplace`, with no separate publishing step.

### Job directory layout

Every run operates on one `<job>` absolute directory (caller-chosen, typically `<cwd>/video-summary-<video-id>`):

```
<job>/
  视频总结/            result_dir — the deliverable, safe to move as a whole
    video.<ext>
    subtitles.srt
    images/            only screenshots actually used in summary.md
    summary.md
  .work/               scratch state, kept across reruns for resumability
    request.json       the URL this job dir is bound to (one job dir = one URL)
    source.json        yt-dlp --dump-single-json cache
    media.json          download_video() result (path, duration, width/height, audio_language)
    ready.json          prepare()'s final combined result; prepare is idempotent via this file
    frames/              candidate PNGs from `frame`, named frame-<captured_ms>.png
    progress-<id>/state.json   one Progress snapshot per progress_id
```

`prepare` is safe to rerun with the same URL/job-dir: it short-circuits on `ready.json` if the video file and SRT still check out, and otherwise resumes from whatever of `media.json`/`source.json` already exists. A `prepare.lock` file prevents two concurrent `prepare` runs on the same job dir.

### Subtitle source priority (implemented in `prepare_locked`)

1. `platform_captions()` — manual captions matching the detected original audio language, then automatic captions, each downloaded via yt-dlp and converted to SRT, then validated with `inspect_srt` (parseable timing, nonzero speech, timeline coverage against video duration for automatic captions on videos ≥120s).
2. `transcribe()` — falls back to local Whisper (`whisper-cli` + the pinned model) only if no platform captions passed validation. Requires an audio stream; fails clearly if `missing_for_transcription` is non-empty.

### Progress reporting model

`Progress` (in `video_summary.py`) writes a single JSON snapshot file per `progress_id`; the MCP panel just reads it. Stages are numeric (`0` dependency setup, `1` download, `2` captions, `3` analysis handled by the Agent itself). `DependencyProgress` and `DownloadProgress` are adapters that translate tool-specific progress signals (Homebrew's PTY output, yt-dlp's `--progress-template` JSON lines, whisper-cli's `--print-progress` stderr) into that same snapshot shape. If no `--progress-id` is given, the same callbacks print plain lines to stderr instead — the script works identically with or without the MCP panel.

Analysis progress (stage 3) is advanced by the Agent itself calling `analysis-progress --checkpoint {highlights,visuals,draft}` at monotonically increasing percentages (25/50/75), since the script has no visibility into the Agent's own reasoning steps.

## Commands

There is no package manager, build step, or test suite for the Python side — it's two stdlib-only scripts with no dependency manager wired up (not even requirements.txt).

Run the CLI directly:

```bash
python3 -B skills/video-summary/scripts/video_summary.py check --job-dir "<absolute job dir>"
python3 -B skills/video-summary/scripts/video_summary.py prepare --job-dir "<absolute job dir>" -- "<video url>"
python3 -B skills/video-summary/scripts/video_summary.py frame --job-dir "<absolute job dir>" --time '00:01:23.500'
```

(`-B` avoids writing `__pycache__`, matching what `SKILL.md` instructs the Agent to run.)

### MCP progress panel (optional, Node ≥20)

`dist/progress.js` is committed, so no build is needed to install or run the panel. Rebuild it only after editing `mcp/progress.mjs` or `mcp/server.mjs`:

```bash
cd mcp
npm ci
npm run build   # esbuild bundles progress.mjs -> dist/progress.js
```

### Plugin install smoke test

```bash
claude plugin marketplace add "<absolute path to this repo>"
claude plugin install video-summary@video-summary-marketplace
claude plugin validate .      # run from the repo root after manifest edits
```

There are no lint or test commands configured in this repo — verify changes by running the CLI against a real URL and job directory, per the acceptance scenarios in [需求文档.md](需求文档.md) section 4 (missing-tools startup, platform-subtitle path, Whisper fallback path, screenshot retry path, moving the delivered folder).

## Key implementation constraints worth knowing before editing

- `format_selector()` encodes the resolution ladder from the requirements: prefer 720p, then 1080p, then the next-highest available ≤1080p before going above; same tier prefers MP4. Don't "simplify" this without re-reading 需求文档.md §2.2.
- `verify_url()` and the `urlsplit` check block embedded credentials/non-HTTP(S) schemes — this is the only input validation boundary before shelling out to yt-dlp.
- `atomic_write`/`write_json` always write via a temp file + `replace()` so a crash mid-run never leaves a half-written state/result file; follow the same pattern for any new on-disk state.
- `progress_id` must match `[a-f0-9]{32}` (enforced both in the Python argparse type and the MCP server's zod schema) — it's minted only by the MCP server's `open_video_summary_progress` tool, never by the script.
- `inspect_srt_text` is the single gate for "is this subtitle file usable" — same function is reused for platform-downloaded SRT and Whisper output, so timing/content validation stays consistent across both sources.
- The whisper model is pinned by exact filename, size, and SHA-256 (`MODEL_NAME`/`MODEL_SIZE`/`MODEL_SHA256`); `install_model` verifies all three before accepting a download. Changing the default model means updating all three constants together and the matching values in `skills/video-summary/references/setup-macos.md`.
