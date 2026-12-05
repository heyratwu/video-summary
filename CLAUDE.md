# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

This repo supports Claude Code and Codex plugins through separate local marketplace manifests. It ships one skill, [video-summary](skills/video-summary/SKILL.md), that an Agent host loads and executes locally on macOS or Windows. Given one YouTube/Bilibili/yt-dlp-supported video URL, it downloads the video, obtains time-coded subtitles (platform captions or local Whisper transcription), has the Agent pick key points from the subtitles, extracts and visually verifies candidate screenshots with FFmpeg, and delivers `视频内容总结.md` + `images/` + `video.srt`.

The product requirements are in [需求文档.md](需求文档.md) (Chinese) — read it for the "why" behind behavior in the scripts. The skill's own instructions to the Agent are in [skills/video-summary/SKILL.md](skills/video-summary/SKILL.md); treat that file as the authoritative spec for runtime behavior, since it is what actually gets fed to an Agent host.

## Architecture

Four cooperating pieces:

1. **`skills/video-summary/scripts/video_summary.py` + `scripts/subtitles.py`** — the only code that touches `yt-dlp`, `ffmpeg`/`ffprobe`, and `whisper-cli`. Invoked as a CLI with subcommands (`check`, `resolve`, `prepare`, `frame`). The Agent never calls yt-dlp/ffmpeg directly — it shells out to this script and reads the JSON it prints on stdout.
2. **`mcp/`** — an optional local stdio MCP server implementing MCP Apps. `server.src.mjs` is the editable server source; `progress.mjs` and `progress.html` provide its live UI. `npm run build` produces the committed standalone `server.mjs` with all server dependencies and UI resources embedded. The panel polls `.work/progress-<id>/state.json` on disk — the same file the Python script writes to. The MCP server and the script communicate only through that JSON file, never directly. It lives at the plugin root (sibling of `skills/`). MCP configs must stay portable — never hardcode machine paths. There are two MCP config files plus one shared file: **`.mcp.json`** at the root is WorkBuddy's default config (WorkBuddy only auto-discovers `.mcp.json` / `mcp.json`, so its host-specific form — `type: stdio`, `cwd: ${CODEBUDDY_PLUGIN_ROOT}`, `connection_origin: environment` — lives there); **`mcp/servers.shared.json`** is the shared config used by Claude Code and Codex, with a portable `${CLAUDE_PLUGIN_ROOT}/mcp/server.mjs` path that both hosts expand (Codex injects `CLAUDE_PLUGIN_ROOT` as a compatibility alias for `PLUGIN_ROOT`). End users need Node.js ≥20 but do not need `npm ci` or `node_modules`. Rebuild the entrypoint after editing any server/UI source.
3. **`SKILL.md`** — the orchestration logic lives here, not in code. It tells the Agent exactly which CLI commands to run, in which order, with which arguments, and how to interpret the JSON results (pick a point in time, call `frame`, view the PNG, decide pass/retry/give up). Changing workflow behavior often means editing `SKILL.md`'s prose, not just the Python.
4. **Plugin manifests** — `.claude-plugin/plugin.json` + `.claude-plugin/marketplace.json` (Claude Code), `.codex-plugin/plugin.json` + `.agents/plugins/marketplace.json` (Codex), and `.codebuddy-plugin/plugin.json` + `.codebuddy-plugin/marketplace.json` (WorkBuddy) each expose the same Skill and progress MCP server to their host. Only WorkBuddy has no `mcpServers` field in its manifest: because `.codebuddy-plugin/plugin.json` declares `$schema: https://agent-plugins.org/schemas/1.0.0/plugin.schema.json`, WorkBuddy switches to its standard Agent Plugins loader, which reads **only the root `mcp.json` (no dot)** — it never reads `.mcp.json`, and it rejects `defer_loading` / `connection_origin` and `${CODEBUDDY_PLUGIN_ROOT}`. That `mcp.json` must carry `$schema: https://agent-plugins.org/schemas/1.0.0/mcp.schema.json`, keep its top-level keys to `$schema` + `mcpServers` only, restrict stdio entries to `type` / `command` / `args` / `env` / `cwd` (`command` must be a single executable token, `cwd` must start with `./` or `${PLUGIN_ROOT}` / `${PLUGIN_DATA}`), and use `${PLUGIN_ROOT}` / `${PLUGIN_DATA}` as its only variables. Without a valid `mcp.json` the plugin exposes no MCP server at all, and WorkBuddy's plugin panels show placeholder entries instead of real server names. The same schema also drops the non-standard `skills: "./skills"` field with a warning — skills still load because WorkBuddy scans the `skills/` directory. Claude Code and Codex both set `mcpServers: "./mcp/servers.shared.json"`, pointing to the same shared file so the two hosts never drift; that file uses `${CLAUDE_PLUGIN_ROOT}`, which both hosts expand. Do not use a bare relative path (`./mcp/server.mjs`) in a plugin MCP config — Claude Code resolves it against the project cwd, not the plugin root, so the server fails to start. Codex caches a snapshot of local plugins when installed, so reinstall after editing any manifest or MCP config.

### Job directory layout

Every run operates on one `<job>` absolute directory, which is also the delivery directory. The Agent calls `resolve` first to get the title-derived `folder` name (first 20 title characters, special characters replaced by `_`, no trailing ellipsis), then uses `<cwd>/<folder>` as `<job>` (or a user-specified location directly). There is no extra `video-summary-<id>` wrapper directory:

```
<job>/               result_dir — the title directory itself
  video.<ext>
  video.srt
  images/            only screenshots actually used in 视频内容总结.md
  视频内容总结.md
  .work/             scratch state, kept across reruns for resumability
    request.json       the URL this job dir is bound to (one job dir = one URL)
    source.json        yt-dlp --dump-single-json cache
    media.json          download_video() result (path, duration, width/height, audio_language)
    ready.json          prepare()'s final combined result; prepare is idempotent via this file
    frames/              candidate PNGs from `frame`, named frame-<captured_ms>.png
    progress-<id>/state.json   one Progress snapshot per progress_id
```

Dependency installation has no video yet, so its panel uses the hidden scratch dir `<cwd>/.video-summary-setup` as `job_dir` instead.

`prepare` is safe to rerun with the same URL/job-dir: it short-circuits on `ready.json` if the video file and SRT still check out, and otherwise resumes from whatever of `media.json`/`source.json` already exists. A `prepare.lock` file prevents two concurrent `prepare` runs on the same job dir.

### Subtitle source priority (implemented in `prepare_locked`)

1. `platform_captions()` — manual captions matching the detected original audio language, then automatic captions, each downloaded via yt-dlp and converted to SRT, then validated with `inspect_srt` (parseable timing, nonzero speech, timeline coverage against video duration for automatic captions on videos ≥120s).
2. `transcribe()` — falls back to local Whisper (`whisper-cli` + the pinned model) only if no platform captions passed validation. Requires an audio stream; fails clearly if `missing_for_transcription` is non-empty.

### Progress reporting model

`Progress` (in `video_summary.py`) writes a single JSON snapshot file per `progress_id`; the MCP panel just reads it. The opening tool returns both `progress_id` and `job_dir` so a reopened panel can locate its snapshot even after the MCP server restarts. Stages are numeric (`0` dependency setup, `1` download, `2` captions); prepare marks progress complete after captions are ready. `DependencyProgress` and `DownloadProgress` are adapters that translate tool-specific progress signals (Homebrew's PTY output, yt-dlp's `--progress-template` JSON lines, whisper-cli's `--print-progress` stderr) into that same snapshot shape. If no `--progress-id` is given, the same callbacks print plain lines to stderr instead — the script works identically with or without the MCP panel.

The Agent runs a silent `check` (no `--progress-id`) first. Only when it reports missing dependencies does it open a `mode: setup` panel and pass that progress id to `check --install`; `prepare` checks dependencies silently so a video panel never flips to the dependency view. During setup, the panel keeps the last known percentage through installing/verifying and ends at 100%.

The Agent continues writing the content summary after the two processing steps complete.

## Commands

There is no package manager, build step, or test suite for the Python side — it's two stdlib-only scripts with no dependency manager wired up (not even requirements.txt).

Run the CLI directly:

```bash
python3 -B skills/video-summary/scripts/video_summary.py check
python3 -B skills/video-summary/scripts/video_summary.py resolve -- "<video url>"
python3 -B skills/video-summary/scripts/video_summary.py prepare --job-dir "<absolute job dir>" -- "<video url>"
python3 -B skills/video-summary/scripts/video_summary.py frame --job-dir "<absolute job dir>" --time '00:01:23.500'
```

(`-B` avoids writing `__pycache__`, matching what `SKILL.md` instructs the Agent to run.)

### MCP progress panel (optional, Node ≥20)

`server.mjs` is committed and standalone, so end users do not need npm. For development, rebuild after editing `mcp/server.src.mjs`, `mcp/progress.mjs` or `mcp/progress.html`:

```bash
cd mcp
npm ci
npm run build   # builds the UI, then embeds it with server dependencies in server.mjs
```

### Plugin install smoke test

```bash
claude plugin marketplace add "<absolute path to this repo>"
claude plugin install video-summary@video-summary-marketplace
claude plugin validate .      # run from the repo root after manifest edits
codex plugin marketplace add "<absolute path to this repo>"
codex plugin add video-summary@video-summary-local
codex plugin list
```

There are no lint or test commands configured in this repo — verify changes by running the CLI against a real URL and job directory, per the acceptance scenarios in [需求文档.md](需求文档.md) section 4 (missing-tools startup, platform-subtitle path, Whisper fallback path, screenshot retry path, moving the delivered folder).

## Key implementation constraints worth knowing before editing

- `format_selector()` encodes the resolution ladder from the requirements: prefer 720p, then 1080p, then the next-highest available ≤1080p before going above; same tier prefers MP4. Don't "simplify" this without re-reading 需求文档.md §2.2.
- `verify_url()` and the `urlsplit` check block embedded credentials/non-HTTP(S) schemes — this is the only input validation boundary before shelling out to yt-dlp.
- `atomic_write`/`write_json` always write via a temp file + `replace()` so a crash mid-run never leaves a half-written state/result file; follow the same pattern for any new on-disk state.
- `progress_id` must match `[a-f0-9]{32}` (enforced both in the Python argparse type and the MCP server's zod schema) — it's minted only by the MCP server's `open_video_summary_progress` tool, never by the script.
- `inspect_srt_text` is the single gate for "is this subtitle file usable" — same function is reused for platform-downloaded SRT and Whisper output, so timing/content validation stays consistent across both sources.
- The whisper model is pinned by exact filename, size, and SHA-256 (`MODEL_NAME`/`MODEL_SIZE`/`MODEL_SHA256`); `install_model` verifies all three before accepting a download. Changing the default model means updating all three constants together and the matching values in `skills/video-summary/references/setup-macos.md` and `setup-windows.md`.
- Platform branches live behind `WINDOWS = os.name == "nt"`; keep macOS behavior byte-identical when touching them. Windows-specific pieces: `FileLock` (msvcrt.locking vs fcntl.flock), `build_path()` (registry PATH + WinGet/scoop/chocolatey dirs vs Homebrew dirs), `install_package()` dispatch (`winget` / `install_whisper_cli` vs `install_formula`'s PTY Homebrew), `download_url()` (stdlib downloader used instead of curl), `CHILD_TEXT`/`CHILD_FLAGS` (UTF-8 + `CREATE_NO_WINDOW`), `configure_stdio()`, the `result_folder()` device-name/trailing-dot guard, and the `MEDIA_SUFFIXES` glob fallback in `download_video()` for code-page-garbled `after_move:filepath` output. `SETUP` points at `references/setup-windows.md` on Windows and `setup-macos.md` elsewhere, and `dependency_status()` reports it as `setup_guide`.
