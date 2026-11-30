"""Select original-language caption tracks and inspect SubRip timing."""

import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


TIMECODE = r"[0-9]{2,}:[0-5][0-9]:[0-5][0-9][,.][0-9]{3}"
TIMING_LINE = re.compile(rf"^({TIMECODE})\s*-->\s*({TIMECODE})(?:\s+.*)?$")
LANGUAGE_TAG = re.compile(r"[a-zA-Z]{2,3}(?:[-_][a-zA-Z0-9]+)*\Z")
NON_SPEECH = re.compile(
    r"[\[（(【]\s*(?:blank_audio|no speech|silence|music|applause|laughter|音乐|音樂|掌声|掌聲)"
    r"\s*[\]）)】]",
    flags=re.IGNORECASE,
)


def timecode_ms(value):
    hours, minutes, seconds = value.replace(",", ".").split(":")
    seconds, milliseconds = seconds.split(".")
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(milliseconds)


def timecode(milliseconds):
    seconds, milliseconds = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def inspect_srt(path: Path, duration):
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (FileNotFoundError, UnicodeError):
        return None
    return inspect_srt_text(content, duration)


def inspect_srt_text(content, duration):
    spans = []
    for block in re.split(r"\n[ \t\u200b]*\n+", content.strip()):
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].strip().isdecimal():
            return None
        timing = TIMING_LINE.fullmatch(lines[1].strip())
        if not timing:
            return None
        start, end = map(timecode_ms, timing.groups())
        if end <= start or start >= duration * 1000 or end > (duration + 2) * 1000:
            return None
        body = NON_SPEECH.sub("", re.sub(r"<[^>]*>", "", " ".join(lines[2:])))
        if any(char.isalnum() for char in body):
            spans.append((start, end))

    if not spans:
        return None
    first = min(start for start, _ in spans)
    last = max(end for _, end in spans)
    return {"cues": len(spans), "first": first / 1000, "last": last / 1000}


def repair_whisper_timing(content, duration):
    """Give Whisper's zero-length cues a short display window without moving their start."""
    def repair(match):
        start, end = map(timecode_ms, match.groups())
        if start != end or start >= duration * 1000:
            return match[0]
        end = min(start + 500, max(start + 1, int(duration * 1000)))
        return f"{timecode(start).replace('.', ',')} --> {timecode(end).replace('.', ',')}"

    return re.sub(rf"^({TIMECODE})\s*-->\s*({TIMECODE})[ \t]*$", repair, content, flags=re.MULTILINE)


def language_tag(value):
    if not isinstance(value, str):
        return ""
    tag = value.casefold().replace("_", "-").removeprefix("ai-").removesuffix("-orig")
    return {"eng": "en", "zho": "zh", "chi": "zh", "jpn": "ja"}.get(tag, tag)


def is_original_track(formats):
    return any(
        variant.get("data") or (
            variant.get("url") and "tlang" not in parse_qs(urlsplit(variant["url"]).query)
        )
        for variant in formats
    )


def caption_candidates(info, selected_audio_language):
    """Yield (yt-dlp language key, switch, reported source) in preference order."""
    manual = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}
    original_tracks = [key for key in automatic if key.lower().endswith("-orig")]
    original = language_tag(
        (original_tracks[0] if len(original_tracks) == 1 else None)
        or info.get("language") or selected_audio_language
    )
    if original in {"und", "mul", "zxx"}:
        original = ""
    base = original.split("-", 1)[0]

    def rank(key):
        tag = language_tag(key)
        return (tag != original, not key.lower().endswith("-orig"))

    def matches(key):
        return language_tag(key).split("-", 1)[0] == base

    manual_keys = [
        key for key, formats in manual.items()
        if LANGUAGE_TAG.fullmatch(key) and not key.lower().startswith("ai-")
        and is_original_track(formats)
    ]
    if original:
        manual_keys = [key for key in manual_keys if matches(key)]
    # Some platforms expose no audio language. Use their listed manual track order.
    for key in sorted(manual_keys, key=rank):
        yield key, "--write-subs", "platform_manual"

    for tracks, flag in ((manual, "--write-subs"), (automatic, "--write-auto-subs")):
        keys = [
            key for key, formats in tracks.items()
            if LANGUAGE_TAG.fullmatch(key) and is_original_track(formats)
            and (flag == "--write-auto-subs" or key.lower().startswith("ai-"))
        ]
        if original:
            keys = [key for key in keys if matches(key)]
        elif len(keys) != 1:
            keys = [key for key in keys if key.lower().endswith("-orig")]
        for key in sorted(keys, key=rank):
            yield key, flag, "platform_automatic"
