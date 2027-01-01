"""Voice synthesis via edge-tts with word timestamps, ASS gold karaoke & light Short atempo."""
from __future__ import annotations

import asyncio
import math
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

import edge_tts

from engine.config import get_channel


def probe_duration(media_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return max(0.0, float(res.stdout.strip()))
    except Exception:
        return 0.0


async def _synthesize_async(text: str, voice: str, rate: str, out_mp3: Path) -> List[Dict]:
    word_events: List[Dict] = []
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    with open(out_mp3, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                word_events.append(
                    {
                        "word": chunk["text"],
                        "start": start_s,
                        "end": start_s + max(0.05, dur_s),
                    }
                )
    return word_events


def _clamp_rate(rate_str: str) -> str:
    """Keep edge-tts speaking rate naturally within -12% to +10%."""
    try:
        val = int(rate_str.replace("%", "").replace("+", "").strip())
    except Exception:
        val = 0
    val = max(-12, min(10, val))
    return f"{val:+d}%"


BACKUP_VOICES: Dict[str, List[str]] = {
    "en": ["en-US-AndrewMultilingualNeural", "en-US-ChristopherNeural", "en-US-GuyNeural", "en-US-BrianNeural"],
    "es": ["es-MX-JorgeNeural", "es-ES-AlvaroNeural", "es-US-AlonsoNeural"],
    "de": ["de-DE-ConradNeural", "de-DE-KillianNeural", "de-AT-JonasNeural"],
    "fr": ["fr-FR-HenriNeural", "fr-FR-RemyMultilingualNeural", "fr-CA-AntoineNeural"],
    "pt": ["pt-BR-AntonioNeural", "pt-PT-DuarteNeural", "pt-BR-FabioNeural"],
    "ja": ["ja-JP-KeitaNeural", "ja-JP-NanamiNeural"],
    "ko": ["ko-KR-InJoonNeural", "ko-KR-SunHiNeural"],
}


def synthesize_scene_voices(
    scenes: List[Dict[str, str]],
    lang: str,
    work_dir: Path,
    video_type: str = "short",
) -> Tuple[Path, List[float], List[Dict]]:
    """Synthesize per-scene MP3s with backoff retries & backup voices (fixes edge-tts 1006 drops)."""
    import time as _time

    ch = get_channel(lang)
    primary_voice = ch["voice"]
    rate = _clamp_rate(ch.get("voice_rate", "+0%"))
    voice_pool = [primary_voice] + [v for v in BACKUP_VOICES.get(lang, []) if v != primary_voice]
    work_dir.mkdir(parents=True, exist_ok=True)

    scene_files: List[Path] = []
    scene_durations: List[float] = []
    all_words: List[Dict] = []
    cursor = 0.0

    for idx, scene in enumerate(scenes):
        txt = (scene.get("narration") or "").strip()
        if not txt:
            continue
        mp3_path = work_dir / f"scene_{idx:03d}.mp3"
        words: List[Dict] = []
        last_exc: Exception | None = None
        for attempt in range(4):
            chosen_voice = voice_pool[min(attempt, len(voice_pool) - 1)]
            chosen_rate = rate if attempt == 0 else "+0%"
            try:
                words = asyncio.run(_synthesize_async(txt, chosen_voice, chosen_rate, mp3_path))
                if mp3_path.exists() and mp3_path.stat().st_size > 200:
                    last_exc = None
                    break
            except Exception as exc:
                last_exc = exc
                print(f"[tts] Retry {attempt + 1}/4 scene {idx} ({lang}, {chosen_voice}): {exc}")
                _time.sleep(1.5 * (attempt + 1))
        if last_exc is not None:
            raise last_exc
        dur = probe_duration(mp3_path)
        if dur <= 0.1:
            dur = max(2.0, len(txt.split()) * 0.42)
        if not words:
            # Evenly estimate word boundaries for CJK/fallback safety
            tokens = txt.split() or [txt]
            step = dur / len(tokens)
            for w_i, tok in enumerate(tokens):
                words.append({"word": tok, "start": w_i * step, "end": (w_i + 1) * step})
        for w in words:
            all_words.append(
                {
                    "word": w["word"],
                    "start": w["start"] + cursor,
                    "end": w["end"] + cursor,
                }
            )
        cursor += dur
        scene_files.append(mp3_path)
        scene_durations.append(dur)

    concat_list = work_dir / "voice_concat.txt"
    with open(concat_list, "w", encoding="utf-8") as f:
        for p in scene_files:
            f.write(f"file '{p.as_posix()}'\n")

    raw_voice = work_dir / "voice_raw.mp3"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(raw_voice),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    total_dur = probe_duration(raw_voice)
    final_voice = work_dir / "voice_final.mp3"

    # Light atempo ONLY if Short exceeds 80s -> bring gently to 75s
    if video_type == "short" and total_dur > 80.0:
        speed = min(1.35, total_dur / 75.0)
        print(f"[tts] Short duration {total_dur:.1f}s > 80s; applying atempo={speed:.3f} -> ~75s")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(raw_voice),
                "-filter:a",
                f"atempo={speed:.4f}",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                str(final_voice),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        scene_durations = [d / speed for d in scene_durations]
        all_words = [
            {"word": w["word"], "start": w["start"] / speed, "end": w["end"] / speed}
            for w in all_words
        ]
    else:
        final_voice.write_bytes(raw_voice.read_bytes())

    return final_voice, scene_durations, all_words


def _ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - math.floor(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _wrap_cjk_two_lines(words: List[Dict], max_chars_per_line: int = 11) -> str:
    """Wrap long CJK karaoke phrases into at most 2 balanced lines using \\N so text never clips."""
    total_chars = sum(len(str(w["word"])) for w in words)
    if total_chars <= max_chars_per_line:
        return "".join(
            f"{{\\kf{max(8, int(round((w['end'] - w['start']) * 100)))}}}{str(w['word']).replace('{', '').replace('}', '').replace(chr(10), ' ').strip()}"
            for w in words
            if str(w["word"]).strip()
        )
    mid = total_chars / 2.0
    acc = 0
    split_idx = max(1, len(words) // 2)
    for i, w in enumerate(words):
        acc += len(str(w["word"]))
        if acc >= mid:
            split_idx = min(len(words) - 1, max(1, i + 1))
            break

    def _fmt(seg: List[Dict]) -> str:
        return "".join(
            f"{{\\kf{max(8, int(round((w['end'] - w['start']) * 100)))}}}{str(w['word']).replace('{', '').replace('}', '').replace(chr(10), ' ').strip()}"
            for w in seg
            if str(w["word"]).strip()
        )

    return f"{_fmt(words[:split_idx])}\\N{_fmt(words[split_idx:])}"


def _wrap_latin_two_lines(words: List[Dict], max_chars_per_line: int = 20) -> str:
    """Wrap long multilingual Latin karaoke phrases into at most 2 balanced lines using \\N."""
    def _fmt(seg: List[Dict]) -> str:
        out: List[str] = []
        for w in seg:
            dur_cs = max(8, int(round((w["end"] - w["start"]) * 100)))
            safe_word = str(w["word"]).replace("{", "").replace("}", "").replace("\n", " ").strip()
            if safe_word:
                out.append(f"{{\\kf{dur_cs}}}{safe_word}")
        return " ".join(out)

    plain = " ".join(str(w["word"]).strip() for w in words if str(w["word"]).strip())
    if len(plain) <= max_chars_per_line or len(words) < 2:
        return _fmt(words)

    mid = len(plain) / 2.0
    acc = 0
    split_idx = len(words) // 2
    for i, w in enumerate(words):
        acc += len(str(w["word"]).strip()) + 1
        if acc >= mid:
            split_idx = min(len(words) - 1, max(1, i + 1))
            break
    return f"{_fmt(words[:split_idx])}\\N{_fmt(words[split_idx:])}"


def build_gold_karaoke_ass(
    words: List[Dict],
    out_ass: Path,
    width: int = 1080,
    height: int = 1920,
    lang: str = "en",
) -> Path:
    """Build crisp Reels/Shorts & Long-form safe-zone gold karaoke .ass subtitles."""
    is_cjk = lang in ("ja", "ko")
    font_name = "Noto Sans CJK JP" if lang == "ja" else ("Noto Sans CJK KR" if lang == "ko" else "Montserrat")
    is_vertical = height > width

    # Strict safe-zone sizing & margins:
    # - Vertical (Reels/Shorts): 9% left, 13% right (clears right icon column), 24% bottom (clears Follow/caption bar)
    # - Horizontal (Long-form): 8% left/right, 10% bottom (clears player scrub bar & controls)
    font_size = (40 if is_cjk else 46) if is_vertical else (36 if is_cjk else 42)
    margin_v = int(height * 0.24) if is_vertical else int(height * 0.10)
    margin_l = int(width * 0.09) if is_vertical else int(width * 0.08)
    margin_r = int(width * 0.13) if is_vertical else int(width * 0.08)

    # Group into short readable lines (merge 1-word orphan into previous line)
    if is_vertical and is_cjk:
        max_words = 6
    elif is_vertical and lang in ("de", "fr", "es", "pt"):
        max_words = 3
    elif is_vertical:
        max_words = 4
    elif is_cjk:
        max_words = 10
    else:
        max_words = 7

    groups: List[List[Dict]] = []
    for i in range(0, len(words), max_words):
        groups.append(words[i : i + max_words])
    if len(groups) >= 2 and len(groups[-1]) == 1:
        groups[-2].extend(groups[-1])
        groups.pop()

    # WrapStyle: 0 = smart balanced wrapping so text NEVER overflows screen edges
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},&H0037AFD4,&H00FAF7F5,&H00140D06,&HA0000000,-1,0,0,0,100,100,0,0,1,3.5,2,2,{margin_l},{margin_r},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for grp in groups:
        if not grp:
            continue
        start_s = grp[0]["start"]
        end_s = max(grp[-1]["end"], start_s + 0.4)
        if is_cjk:
            # Explicit 2-line balanced wrap for CJK so long lines never clip on left/right edges
            text = _wrap_cjk_two_lines(grp, max_chars_per_line=11 if is_vertical else 22)
        else:
            # Explicit 2-line balanced wrap for long multilingual Latin phrases
            text = _wrap_latin_two_lines(grp, max_chars_per_line=18 if is_vertical else 38)
        if not text:
            continue
        # Anchor every cue bottom-center (\an2) inside the safe margins
        lines.append(f"Dialogue: 0,{_ass_time(start_s)},{_ass_time(end_s)},Default,,0,0,0,,{{\\an2}}{text}\n")

    out_ass.write_text("".join(lines), encoding="utf-8")
    return out_ass
