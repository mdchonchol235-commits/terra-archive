"""Ultra-clean music-free documentary audio mixer (zero hiss, subtle natural bed, -14 LUFS)."""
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
    """Mix clean voiceover + whisper-subtle filtered ambient SFX + soft whoosh, ZERO music, -14 LUFS."""
    total_dur = max(1.0, sum(scene_durations))
    mood = sfx_mood if sfx_mood in ("ocean", "rain", "wind", "space") else "ocean"
    ambient = _pick_sfx(mood) or _pick_sfx("ocean")
    whoosh = _pick_sfx("whoosh")

    inputs = ["-i", str(voice_path)]
    # Clean documentary voice: cut sub-rumble + very gentle de-esser/warmth
    filter_parts = ["[0:a]aresample=48000,highpass=f=80,lowpass=f=12000,volume=1.0[voice]"]
    mix_labels = ["[voice]"]
    input_idx = 1

    if ambient and ambient.exists():
        # Filter out harsh hiss frequencies (lowpass 420Hz) and keep bed ultra-subtle (0.032)
        inputs += ["-stream_loop", "-1", "-i", str(ambient)]
        filter_parts.append(
            f"[{input_idx}:a]atrim=0:{total_dur:.2f},aresample=48000,"
            f"highpass=f=50,lowpass=f=420,volume=0.032[amb]"
        )
        mix_labels.append("[amb]")
        input_idx += 1

    # Soft cinematic scene-change whoosh transitions (lowpass 900Hz, volume 0.045)
    if whoosh and whoosh.exists() and len(scene_durations) > 1:
        cum = 0.0
        added = 0
        for d in scene_durations[:-1]:
            cum += d
            if added >= 16:
                break
            delay_ms = max(0, int(cum * 1000) - 200)
            inputs += ["-i", str(whoosh)]
            lbl = f"wh{added}"
            filter_parts.append(
                f"[{input_idx}:a]aresample=48000,highpass=f=90,lowpass=f=900,"
                f"adelay={delay_ms}|{delay_ms},volume=0.045[{lbl}]"
            )
            mix_labels.append(f"[{lbl}]")
            input_idx += 1
            added += 1

    mix_in = "".join(mix_labels)
    # normalize=0 prevents amix from pumping background noise up during speech pauses!
    filter_parts.append(
        f"{mix_in}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0,"
        f"alimiter=limit=0.95,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9[out]"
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
        print(f"[audio] SFX mix fallback to clean voice-only loudnorm: {res.stderr[-300:]}")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(voice_path),
                "-af",
                "highpass=f=80,loudnorm=I=-14:TP=-1.5:LRA=9",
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
