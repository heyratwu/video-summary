#!/usr/bin/env python3
"""Check dependencies, prepare a video and its SRT, or extract a candidate frame."""

import argparse
import errno
import fcntl
import hashlib
import json
import math
import os
import platform
import pty
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections import deque
from fractions import Fraction
from pathlib import Path
from urllib.parse import urlsplit

from subtitles import (TIMECODE, caption_candidates, inspect_srt, inspect_srt_text, language_tag,
                       repair_whisper_timing, timecode, timecode_ms)


MODEL_NAME = "ggml-large-v3-turbo-q5_0.bin"
MODEL_SIZE = 574_041_195
MODEL_SHA256 = "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"
MODEL_URL = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{MODEL_NAME}"
DEFAULT_MODEL = Path.home() / "Library" / "Caches" / "video-summary" / MODEL_NAME
SETUP = Path(__file__).resolve().parents[1] / "references" / "setup-macos.md"
ENV = dict(os.environ)
ENV["PATH"] = os.pathsep.join(filter(None, (
    os.environ.get("PATH"), "/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".local/bin"),
)))


MEDIA_TOOLS = {"yt-dlp": "--version", "ffmpeg": "-version", "ffprobe": "-version",
               "whisper-cli": "--help"}
REQUIRED_TOOLS = ("yt-dlp", "ffmpeg", "ffprobe")
DEPENDENCIES = (*MEDIA_TOOLS, "whisper-model", "youtube-js")


class SkillError(Exception):
    pass


def executable(name):
    return shutil.which(name, path=ENV["PATH"])


def model_path():
    value = os.environ.get("VIDEO_SUMMARY_WHISPER_MODEL")
    return Path(value).expanduser().resolve() if value else DEFAULT_MODEL


def model_is_ready(path):
    try:
        if not path.is_file() or path.stat().st_size != MODEL_SIZE:
            return False
        with path.open("rb") as model:
            return model.read(4) == b"lmgg"
    except OSError:
        return False


def check_tool(name):
    path = executable(name)
    if path:
        run([path, MEDIA_TOOLS[name]], f"{name} check")
    return path


def dependency_status(report=None):
    tools, tool_errors = {}, {}
    for name in MEDIA_TOOLS:
        if report:
            report((name,), "checking")
        try:
            tools[name] = check_tool(name)
        except (SkillError, OSError) as error:
            tool_errors[name] = str(error)
            tools[name] = None
        if report:
            report((name,), "ready" if tools[name] else "missing")
    model = model_path()
    if report:
        report(("whisper-model",), "checking")
    ready = model_is_ready(model)
    if report:
        report(("whisper-model",), "ready" if ready else "missing")
        report(("youtube-js",), "checking")
    js_runtime = executable("deno") or executable("node")
    if report:
        report(("youtube-js",), "ready" if js_runtime else "missing")
    return {
        "platform": platform.system(),
        "tools": tools,
        "tool_errors": tool_errors,
        "missing_required": [name for name in REQUIRED_TOOLS if not tools[name]],
        "missing_for_transcription": [name for name, available in (
            ("whisper-cli", tools["whisper-cli"]), ("whisper-model", ready),
        ) if not available],
        "whisper_model": str(model),
        "youtube_js_runtime": js_runtime,
        "setup_guide": str(SETUP),
    }


def run(args, stage, progress_line=None, *, stream="stdout"):
    if progress_line is None:
        result = subprocess.run(args, env=ENV, capture_output=True, text=True, errors="replace")
    else:
        other = "stderr" if stream == "stdout" else "stdout"
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", errors="replace") as log:
            with subprocess.Popen(args, env=ENV, text=True, errors="replace",
                                  **{stream: subprocess.PIPE, other: log}) as child:
                try:
                    lines = [line for line in getattr(child, stream) if not progress_line(line)]
                except BaseException:
                    if child.poll() is None:
                        child.terminate()
                    raise
                code = child.wait()
            log.seek(0)
            output = {stream: "".join(lines), other: log.read()}
        result = subprocess.CompletedProcess(args, code, **output)
    if result.returncode != 0:
        detail = (result.stderr.strip() or result.stdout.strip())[-2200:]
        raise SkillError(f"{stage} failed ({result.returncode}): {detail}")
    return result


DOWNLOAD_PERCENT = re.compile(r"^[#\s]*(\d{1,3}(?:\.\d+)?)%\s*$")
TERMINAL_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
BREW_DOWNLOAD_SIZE = re.compile(r"\bDownloading\s+([\d.]+)\s*(B|KB|MB|GB)/\s*([\d.]+)\s*(B|KB|MB|GB)\b")
BYTE_UNITS = {"B": 1, "KB": 1_000, "MB": 1_000_000, "GB": 1_000_000_000}


def install_formula(formula, names, report):
    report(names, "installing")
    brew = executable("brew")
    if not brew:
        raise SkillError(f"Homebrew is required to install {formula}. See {SETUP}.")

    env = {**ENV, "HOMEBREW_NO_COLOR": "1", "HOMEBREW_NO_AUTO_UPDATE": "1",
           "NONINTERACTIVE": "1", "LC_ALL": "C", "TERM": "xterm", "COLUMNS": "160"}
    package_line = re.compile(rf"\b(?:Bottle|Formula) {re.escape(formula)} \(")
    recent = deque(maxlen=20)
    master, slave = pty.openpty()
    # Homebrew emits live byte counts only when its output is a terminal.
    with os.fdopen(master, encoding="utf-8", errors="replace") as output, os.fdopen(slave, "wb") as terminal:
        with subprocess.Popen([brew, "install", "--formula", formula], env=env, stdin=subprocess.DEVNULL,
                              stdout=terminal, stderr=terminal, start_new_session=True) as child:
            terminal.close()
            try:
                while True:
                    try:
                        line = output.readline()
                    except OSError as error:
                        if error.errno == errno.EIO:  # PTY closed by the child.
                            break
                        raise
                    if not line:
                        break
                    line = TERMINAL_ESCAPE.sub("", line)
                    if not line.strip():
                        continue
                    if package_line.search(line):
                        sizes = BREW_DOWNLOAD_SIZE.search(line)
                        if sizes:
                            received, received_unit, total, total_unit = sizes.groups()
                            downloaded = float(received) * BYTE_UNITS[received_unit]
                            expected = float(total) * BYTE_UNITS[total_unit]
                            if expected > 0:
                                report(names, "downloading", min(100, int(100 * downloaded / expected)), "file")
                        continue
                    match = DOWNLOAD_PERCENT.fullmatch(line)
                    if match:
                        report(names, "downloading", min(100, int(float(match[1]))), "file")
                        continue
                    recent.append(line)
                    if re.match(r"^==>\s+(?:Fetching|Downloading)\b", line):
                        report(names, "downloading")
                    elif re.match(r"^==>\s+(?:Installing|Pouring|Building)\b", line):
                        report(names, "installing")
            except BaseException:
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                raise
            code = child.wait()
    if code:
        raise SkillError(f"Homebrew install {formula} failed ({code}): {''.join(recent).strip()[-2200:]}")


def install_model(report):
    names = ("whisper-model",)
    report(names, "downloading")
    destination = model_path()
    if destination.resolve() != DEFAULT_MODEL.resolve():
        raise SkillError(f"Invalid model at VIDEO_SUMMARY_WHISPER_MODEL={destination}. See {SETUP}.")
    curl = executable("curl")
    if not curl:
        raise SkillError(f"Missing curl. See {SETUP}.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if model_is_ready(destination):
            return
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=f".{MODEL_NAME}.",
                                         suffix=".part", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            def download_line(line):
                match = DOWNLOAD_PERCENT.fullmatch(line)
                if match:
                    report(names, "downloading", min(100, int(float(match[1]))), "bytes")
                return bool(match)

            run([curl, "-q", "--fail", "--location", "--retry", "2", "--connect-timeout", "25",
                 "--progress-bar", "--output", str(temporary), MODEL_URL],
                "Whisper model download", download_line, stream="stderr")
            report(names, "verifying")
            digest = hashlib.sha256()
            with temporary.open("rb") as model:
                for chunk in iter(lambda: model.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != MODEL_SHA256 or not model_is_ready(temporary):
                raise SkillError("The downloaded Whisper model failed integrity verification.")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


def install_dependencies(status, group, report):
    missing = status["missing_required" if group == "required" else "missing_for_transcription"]
    packages = (("yt-dlp", ("yt-dlp",)), ("ffmpeg", ("ffmpeg", "ffprobe"))) if group == "required" else (
        ("whisper.cpp", ("whisper-cli",)), (None, ("whisper-model",)),
    )
    for formula, tools in packages:
        names = tuple(name for name in tools if name in missing)
        if not names:
            continue
        if formula:
            install_formula(formula, names, report)
            report(names, "verifying")
            for name in names:
                if not check_tool(name):
                    raise SkillError(f"{name} is still unavailable after installation. See {SETUP}.")
                report((name,), "ready")
        else:
            install_model(report)
            report(names, "ready")


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def write_json(path, value):
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def progress_id(value):
    if not re.fullmatch(r"[a-f0-9]{32}", value):
        raise argparse.ArgumentTypeError("Use the progress_id returned by the MCP tool.")
    return value


ANALYSIS_CHECKPOINTS = {"highlights": 25, "visuals": 50, "draft": 75}


class Progress:
    def __init__(self, job, identifier):
        self.job = job
        self.path = job / ".work" / f"progress-{identifier}" / "state.json"
        self.current = {"stage": 1, "state": "running", "detail": None, "percent": None, "basis": None}

    def start(self):
        self.path.parent.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.path.parent.mkdir()
        except FileExistsError:
            raise SkillError("Open a new progress panel before retrying prepare.") from None

    def update(self, stage, detail=None, percent=None, basis=None):
        self.save({"stage": stage, "state": "running", "detail": detail, "percent": percent, "basis": basis})

    def save(self, snapshot):
        write_json(self.path, snapshot)
        self.current = snapshot
        return snapshot

    def measure(self, percent, basis):
        snapshot = {**self.current, "percent": percent, "basis": basis}
        if snapshot != self.current:
            self.save(snapshot)

    def report_analysis(self, *, outcome=None, checkpoint=None):
        with self.path.with_name("finish.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            current = read_json(self.path)
            if current["state"] == outcome:
                return current
            if current["state"] != "running":
                raise SkillError("This progress run has already ended.")
            if current["stage"] != 3:
                raise SkillError("Wait for prepare to finish before reporting the analysis outcome.")
            if checkpoint:
                percent = ANALYSIS_CHECKPOINTS[checkpoint]
                if percent <= (current.get("percent") or 0):
                    return current
                return self.save({**current, "checkpoint": checkpoint, "percent": percent,
                                  "basis": "milestones"})
            if outcome == "complete":
                result = self.job / "视频总结"
                if any(not file.is_file() or not file.stat().st_size
                       for file in (result / "summary.md", result / "subtitles.srt")):
                    raise SkillError("Finish and verify summary.md and subtitles.srt first.")
                current["percent"] = 100
            return self.save({**current, "state": outcome})


class DependencyProgress:
    def __init__(self, progress):
        self.progress = progress
        self.items = {name: {"state": "pending"} for name in DEPENDENCIES}
        self.save("running")

    def save(self, state):
        if self.progress:
            self.progress.save({"stage": 0, "state": state, "detail": None,
                                "setup": {"items": dict(self.items)}})

    def report(self, names, state, percent=None, basis=None):
        entry = {"state": state, "percent": percent, "basis": basis}
        if all(self.items[name] == entry for name in names):
            return
        self.items.update(dict.fromkeys(names, entry))
        if self.progress:
            self.save("running")
        else:
            measurement = f" {percent}%" if percent is not None else ""
            if basis == "file":
                measurement += " (current file)"
            print(f"{', '.join(names)}: {state}{measurement}", file=sys.stderr, flush=True)

    def fail(self):
        for name, entry in self.items.items():
            if entry["state"] in ("checking", "downloading", "installing", "verifying"):
                self.items[name] = {**entry, "state": "failed"}
        self.save("failed")


class DownloadProgress:
    def __init__(self, progress):
        self.progress = progress
        self.tracks = {}

    def line(self, line):
        prefix, _, payload = line.partition(" ")
        if prefix not in {"VS_FORMATS", "VS_DOWNLOAD"}:
            return False
        try:
            event = json.loads(payload)
        except ValueError:
            return True
        if prefix == "VS_FORMATS":
            for track in event:
                exact, estimate = track.get("filesize"), track.get("filesize_approx")
                self.tracks[track["format_id"]] = (0, exact or estimate, not exact, False)
            return True

        identifier, stats = event["id"], event["progress"]
        if self.tracks and identifier not in self.tracks:
            return True
        downloaded = stats.get("downloaded_bytes") or 0
        _, total, estimated, _ = self.tracks.get(identifier, (0, None, False, False))
        exact = stats.get("total_bytes")
        guess = stats.get("total_bytes_estimate")
        finished = stats["status"] == "finished"
        if finished:
            # The final byte count also resolves unknown or approximate track sizes.
            total, estimated = downloaded or exact or total, False
            downloaded = total or 0
        elif exact:
            total, estimated = exact, False
        elif guess and (not total or estimated):
            total, estimated = guess, True
        self.tracks[identifier] = (downloaded, total, estimated, finished)
        tracks = self.tracks.values()
        if all(track[1] and track[1] > 0 for track in tracks):
            maximum = 100 if all(track[3] for track in tracks) else 99
            percent = min(maximum, int(100 * sum(track[0] for track in tracks) / sum(track[1] for track in tracks)))
            basis = "estimated_bytes" if any(track[2] for track in tracks) else "bytes"
            self.progress.measure(percent, basis)
        return True


def yt_args(path):
    args = [path, "--ignore-config", "--no-playlist", "--no-progress", "--socket-timeout", "25"]
    if not executable("deno") and executable("node"):
        args.extend(("--js-runtimes", "node"))
    return args


def resolution(format_info):
    width = format_info.get("width") or 0
    height = format_info.get("height") or 0
    return min(width, height) if width and height else height or width


def format_selector(info):
    sizes = {
        resolution(item) for item in (info.get("formats") or [])
        if item.get("vcodec") != "none" and not item.get("has_drm")
    } - {0}
    tiers = sorted(sizes, key=lambda size: (
        size != 720, size != 1080, size > 1080, size if size > 1080 else -size,
    ))
    options = []
    for size in tiers:
        landscape = f"bv*[height={size}][width>=?{size}]"
        portrait = f"bv*[width={size}][height>?{size}]"
        video = f"({landscape}/{portrait})"
        options.extend((f"{video}+ba", video))
    return "/".join([*options, "bv*+ba", "bv*"])


def verify_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
            or parsed.password or any(char.isspace() for char in url)):
        raise SkillError("Provide one HTTP(S) video URL with no embedded credentials.")


def inspect_video(url, yt):
    inspection = run(yt + [
        "--simulate", "--dump-single-json", "--write-subs", "--write-auto-subs", "--", url,
    ], "Video inspection")
    info = json.loads(inspection.stdout)
    if info.get("_type") in {"playlist", "multi_video"}:
        raise SkillError("The URL resolves to a collection. Provide a single video or part URL.")
    if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming", "post_live"}:
        raise SkillError("The video is not yet available as completed on-demand media.")
    return info


def download_video(info, metadata, result_dir, yt, tools, progress=None):
    transfer_args = []
    progress_line = None
    if progress:
        progress_line = DownloadProgress(progress).line
        transfer_args = [
            "--progress", "--newline", "--progress-delta", "0.75",
            "--print", "before_dl:VS_FORMATS %(requested_formats.:.{format_id,filesize,filesize_approx})j",
            "--progress-template",
            'download:VS_DOWNLOAD {"id":%(info.format_id)j,'
            '"progress":%(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate})j}',
        ]
    result = run(yt + [
        "--load-info-json", str(metadata), "--force-overwrites", "--no-simulate",
        "--print", "after_move:filepath", "--format", format_selector(info),
        "--format-sort-force", "--format-sort", "vext:mp4,lang,aext:m4a",
        "--merge-output-format", "mp4/mkv", "--output", str(result_dir / "video.%(ext)s"),
    ] + transfer_args, "Video download", progress_line)
    paths = result.stdout.strip().splitlines()
    video = Path(paths[-1]).resolve() if paths else None
    if not video or video.parent != result_dir or not video.is_file():
        raise SkillError("yt-dlp did not report a downloaded media file.")

    if progress:
        progress.update(1, detail="download_verify", percent=100)
    probe = run([tools["ffprobe"], "-v", "error", "-show_streams", "-show_format",
                 "-of", "json", str(video)], "Media probe")
    media = json.loads(probe.stdout)
    streams = media.get("streams", [])
    video_stream = next((stream for stream in streams if stream["codec_type"] == "video"), None)
    audio = next((stream for stream in streams if stream["codec_type"] == "audio"), {})
    if not video_stream or not video_stream.get("width") or not video_stream.get("height"):
        raise SkillError("The local file has no readable video stream.")
    duration = media.get("format", {}).get("duration") or video_stream.get("duration")
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        raise SkillError("Cannot determine the video duration.") from None
    if not math.isfinite(duration) or duration <= 0:
        raise SkillError("The video has no positive duration.")
    run([tools["ffmpeg"], "-v", "error", "-nostdin", "-xerror", "-i", str(video),
         "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"], "Video decode check")
    return {
        "title": info.get("title") or info.get("id") or "Untitled video",
        "source_url": info.get("webpage_url") or info.get("original_url"),
        "duration": duration,
        "width": video_stream["width"], "height": video_stream["height"],
        "video": str(video), "has_audio": bool(audio),
        "audio_language": audio.get("tags", {}).get("language"),
    }


def platform_captions(info, state, metadata, work, output, yt):
    for key, flag, source in caption_candidates(info, state["audio_language"]):
        with tempfile.TemporaryDirectory(prefix="captions-", dir=work) as directory:
            folder = Path(directory)
            try:
                run(yt + [
                    "--load-info-json", str(metadata), "--skip-download", flag, "--no-simulate",
                    "--sub-langs", re.escape(key), "--sub-format", "srt/vtt/ttml/ass/best",
                    "--convert-subs", "srt", "--output", str(folder / "track.%(ext)s"),
                ], f"Platform captions ({key})")
            except SkillError as error:
                print(error, file=sys.stderr)
                continue

            srt = next(folder.glob("*.srt"), None)
            stats = inspect_srt(srt, state["duration"]) if srt else None
            if not stats:
                continue
            duration = state["duration"]
            if (source == "platform_automatic" and state["has_audio"] and duration >= 120
                    and stats["last"] - stats["first"] < duration * 0.2):
                print(f"Skipping automatic captions ({key}) with sparse timeline coverage.", file=sys.stderr)
                continue
            atomic_write(output, srt.read_bytes())
            return {"source": source, "language": language_tag(key), **stats}
    return None


def transcribe(state, output, work, status, progress=None):
    if not state["has_audio"]:
        raise SkillError("No usable platform subtitles or audio stream were found.")
    tools = status["tools"]
    missing = status["missing_for_transcription"]
    if missing:
        raise SkillError(f"Local transcription requires {', '.join(missing)}. See {SETUP}. "
                         "Then rerun prepare with the same URL and job directory.")

    audio = work / "audio.wav"
    run([tools["ffmpeg"], "-v", "error", "-nostdin", "-y", "-i", state["video"],
         "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio)],
        "Audio extraction")
    prefix = work / "whisper"
    srt = prefix.with_suffix(".srt")
    srt.unlink(missing_ok=True)
    whisper = [tools["whisper-cli"], "-m", status["whisper_model"], "-f", str(audio),
               "-l", "auto", "-osrt", "-of", str(prefix)]
    progress_line = None
    if progress:
        whisper.append("--print-progress")

        def progress_line(line):
            match = re.match(r"^whisper_print_progress_callback:\s*progress\s*=\s*(\d{1,3})%", line)
            if match:
                progress.measure(min(100, int(match[1])), "audio")
            return bool(match)

    result = run(whisper, "Local Whisper transcription", progress_line, stream="stderr")
    if progress:
        progress.update(2, detail="subtitle_verify", percent=100, basis="audio")
    content = srt.read_text(encoding="utf-8-sig") if srt.is_file() else ""
    content = repair_whisper_timing(content, state["duration"])
    stats = inspect_srt_text(content, state["duration"])
    if not stats:
        raise SkillError("Local Whisper returned no usable time-coded speech. "
                         f"Video: {state['video']}. Audio: {audio}.")
    detected = re.search(r"auto-detected language:\s*([\w-]+)", result.stderr)
    atomic_write(output, content.encode("utf-8"))
    return {"source": "whisper_local", "language": detected[1] if detected else None, **stats}


def prepare_locked(url, work, result_dir, status, progress=None):
    request = work / "request.json"
    state_path = work / "media.json"
    metadata = work / "source.json"
    ready_path = work / "ready.json"
    output = result_dir / "subtitles.srt"
    if request.exists() and read_json(request)["url"] != url:
        raise SkillError("This job directory belongs to another URL. Use a new directory.")
    write_json(request, {"url": url})

    if ready_path.exists():
        ready = read_json(ready_path)
        if Path(ready["video"]).is_file() and inspect_srt(output, ready["duration"]):
            return ready
        ready_path.unlink()

    tools = status["tools"]
    yt = yt_args(tools["yt-dlp"])
    state = read_json(state_path) if state_path.exists() else None
    if not state or not metadata.is_file() or not Path(state["video"]).is_file():
        info = inspect_video(url, yt)
        write_json(metadata, info)
        state = download_video(info, metadata, result_dir, yt, tools, progress)
        state["source_url"] = state["source_url"] or url
        write_json(state_path, state)
    else:
        info = read_json(metadata)

    if progress:
        progress.update(2, detail="platform_captions")
    captions = platform_captions(info, state, metadata, work, output, yt)
    if not captions:
        if progress:
            progress.update(2, detail="local_whisper")
        captions = transcribe(state, output, work, status, progress)
    ready = {**state, "captions": captions, "srt": str(output), "result_dir": str(result_dir)}
    write_json(ready_path, ready)
    return ready


def prepare(url, job, progress=None):
    verify_url(url)
    setup = DependencyProgress(progress) if progress else None
    try:
        status = dependency_status(setup.report if setup else None)
    except (SkillError, OSError, ValueError, KeyboardInterrupt):
        if setup:
            setup.fail()
        raise
    if status["missing_required"]:
        raise SkillError(f"Missing {', '.join(status['missing_required'])}. See {SETUP}.")
    if progress:
        progress.update(1)
    work = job / ".work"
    work.mkdir(parents=True, exist_ok=True)
    result_dir = job / "视频总结"
    (result_dir / "images").mkdir(parents=True, exist_ok=True)
    with (work / "prepare.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SkillError("Another prepare process is using this job directory.") from None
        return prepare_locked(url, work, result_dir, status, progress)


def parse_time(value):
    if re.fullmatch(TIMECODE, value):
        return timecode_ms(value)
    if re.fullmatch(r"[0-9]+(?:\.[0-9]{1,3})?", value):
        whole, _, fraction = value.partition(".")
        return int(whole) * 1000 + int(fraction.ljust(3, "0"))
    raise argparse.ArgumentTypeError("Use seconds to millisecond precision or HH:MM:SS.mmm.")


def extract_frame(job, requested_ms, offset):
    work = job / ".work"
    ready = work / "ready.json"
    if not ready.is_file():
        raise SkillError("Run prepare successfully before selecting screenshots.")
    state = read_json(ready)
    target_ms = requested_ms + offset * 1000
    if not 0 <= target_ms < state["duration"] * 1000:
        return {"status": "out_of_bounds", "target_seconds": target_ms / 1000}

    ffmpeg = executable("ffmpeg")
    if not ffmpeg:
        raise SkillError(f"Missing ffmpeg. See {SETUP}.")
    candidates = work / "frames"
    candidates.mkdir(exist_ok=True)
    target = f"{target_ms // 1000}.{target_ms % 1000:03d}"
    with tempfile.NamedTemporaryFile(dir=candidates, suffix=".png", delete=False) as file:
        temporary = Path(file.name)
    try:
        result = run([ffmpeg, "-hide_banner", "-loglevel", "info", "-nostdin", "-y",
                      "-copyts", "-start_at_zero", "-ss", target, "-i", state["video"],
                      "-map", "0:v:0", "-vf", "showinfo", "-frames:v", "1", "-update", "1",
                      str(temporary)], "Frame extraction")
        time_base = re.search(r"\bconfig in time_base:\s*(\d+/\d+)", result.stderr)
        timestamp = re.search(r"\bn:\s*0\s+pts:\s*(-?\d+)", result.stderr)
        if not time_base or not timestamp or not temporary.stat().st_size:
            return {"status": "no_frame", "target_seconds": target_ms / 1000}
        actual_ms = max(0, round(int(timestamp[1]) * Fraction(time_base[1]) * 1000))
        image = candidates / f"frame-{actual_ms:09d}.png"
        temporary.replace(image)
    finally:
        temporary.unlink(missing_ok=True)
    return {"status": "candidate", "path": str(image), "target_seconds": target_ms / 1000,
            "captured_seconds": actual_ms / 1000, "captured_timecode": timecode(actual_ms)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check local tools and Whisper model readiness")
    check.add_argument("--install", choices=("required", "transcription"),
                       help="install missing dependencies for the chosen group, then check again")
    check.add_argument("--progress-id", type=progress_id)
    check.add_argument("--job-dir", type=Path)
    prep = commands.add_parser("prepare", help="download one video and obtain time-coded captions")
    prep.add_argument("url")
    prep.add_argument("--progress-id", type=progress_id)
    frame = commands.add_parser("frame", help="extract one candidate PNG for Agent review")
    frame.add_argument("--time", type=parse_time, required=True)
    frame.add_argument("--offset", type=int, choices=(-1, 0, 1), default=0)
    finish = commands.add_parser("finish-progress", help="report the outcome of an MCP App run")
    finish.add_argument("--outcome", choices=("complete", "failed"), required=True)
    analysis = commands.add_parser("analysis-progress", help="report a completed analysis checkpoint")
    analysis.add_argument("--checkpoint", choices=ANALYSIS_CHECKPOINTS, required=True)
    for command in (finish, analysis):
        command.add_argument("--progress-id", type=progress_id, required=True)
    for command in (prep, frame, finish, analysis):
        command.add_argument("--job-dir", type=Path, required=True)

    args = parser.parse_args()
    progress = None
    try:
        if args.command == "check":
            if args.progress_id and not args.job_dir:
                check.error("--progress-id requires --job-dir")
            if args.progress_id:
                requested_progress = Progress(args.job_dir.expanduser().resolve(), args.progress_id)
                requested_progress.start()
                progress = requested_progress
            setup = DependencyProgress(progress) if progress or args.install else None
            report = setup.report if setup else None
            try:
                status = dependency_status(report)
                if args.install:
                    install_dependencies(status, args.install, report)
                    status = dependency_status(report)
            except (SkillError, OSError, ValueError, KeyboardInterrupt):
                if setup:
                    setup.fail()
                raise
            if setup:
                setup.save("complete")
            print(json.dumps(status, ensure_ascii=False, indent=2))
            return int(bool(status["missing_required"]))
        job = args.job_dir.expanduser().resolve()
        if args.command == "prepare":
            if args.progress_id:
                requested_progress = Progress(job, args.progress_id)
                requested_progress.start()
                progress = requested_progress
                progress.update(1)
            result = prepare(args.url, job, progress)
            if progress:
                progress.update(3, detail=result["captions"]["source"], percent=0, basis="milestones")
        elif args.command == "frame":
            result = extract_frame(job, args.time, args.offset)
        elif args.command == "analysis-progress":
            result = Progress(job, args.progress_id).report_analysis(checkpoint=args.checkpoint)
        else:
            result = Progress(job, args.progress_id).report_analysis(outcome=args.outcome)
    except (SkillError, OSError, ValueError, KeyboardInterrupt) as error:
        if progress:
            try:
                progress.save({**progress.current, "state": "failed"})
            except OSError as progress_error:
                print(f"video-summary progress: {progress_error}", file=sys.stderr)
        print(f"video-summary: {error or 'Interrupted'}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
