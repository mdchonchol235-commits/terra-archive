"""Music-free natural ambient SFX mixer with scene-change whoosh and -14 LUFS normalization."""
from __future__ import annotations

import random
import subprocess
from pathlib import Path
from typing import List

from engine.config import SFX_DIR


def _pick_sfx(category: str) -> Path | None:
    folder = SFX_DIR / category
    if not folder.exists():
        return None
    files = sorted(folder.glob("*.wav"))
    return random.choice(files) if files else None


def mix_audio_with_sfx(
    voice_path: Path,
    scene_durations: List[float],
    sfx_mood: str,
    out_wav: Path,
) -> Path:
    """Mix voiceover + natural ambient SFX + scene-change whoosh, ZERO music, -14 LUFS."""
    total_dur = max(1.0, sum(scene_durations))
    mood = sfx_mood if sfx_mood in ("ocean", "rain", "wind", "space") else "ocean"
    ambient = _pick_sfx(mood) or _pick_sfx("ocean")
    whoosh = _pick_sfx("whoosh")

    inputs = ["-i", str(voice_path)]
    filter_parts = [f"[0:a]aresample=48000,volume=1.0[voice]"]
    mix_labels = ["[voice]"]
    input_idx = 1

    if ambient and ambient.exists():
        inputs += ["-stream_loop", "-1", "-i", str(ambient)]
        filter_parts.append(
            f"[{input_idx}:a]atrim=0:{total_dur:.2f},aresample=48000,volume=0.14[amb]"
        )
        mix_labels.append("[amb]")
        input_idx += 1

    # Add gentle scene-change whoosh transitions (cap at 18 so filter graph stays snappy)
    if whoosh and whoosh.exists() and len(scene_durations) > 1:
        cum = 0.0
        added = 0
        for d in scene_durations[:-1]:
            cum += d
            if added >= 18:
                break
            delay_ms = max(0, int(cum * 1000) - 180)
            inputs += ["-i", str(whoosh)]
            lbl = f"wh{added}"
            filter_parts.append(
                f"[{input_idx}:a]aresample=48000,adelay={delay_ms}|{delay_ms},volume=0.12[{lbl}]"
            )
            mix_labels.append(f"[{lbl}]")
            input_idx += 1
            added += 1

    mix_in = "".join(mix_labels)
    filter_parts.append(
        f"{mix_in}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2,"
        f"loudnorm=I=-14:TP=-1.5:LRA=11[out]"
    )
    filter_complex = ";".join(filter_parts)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-ar",
        "48000",
        "-ac",
        "2",
        str(out_wav),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        print(f"[audio] SFX mix fallback to voice-only loudnorm: {res.stderr[-300:]}")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(voice_path),
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-ar",
                "48000",
                "-ac",
                "2",
                str(out_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return out_wav
