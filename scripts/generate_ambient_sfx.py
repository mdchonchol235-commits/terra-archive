"""Generate pure synthetic natural ambient SFX WAV files (zero music, 100% copyright-free)."""
from __future__ import annotations

import sys
import wave
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import numpy as np

from engine.config import SFX_DIR

SR = 44100


def _write_wav(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def _lowpass_noise(duration: float, alpha: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 0.4, int(SR * duration))
    out = np.zeros_like(noise)
    acc = 0.0
    for i, x in enumerate(noise):
        acc = (1 - alpha) * acc + alpha * x
        out[i] = acc
    peak = np.max(np.abs(out)) or 1.0
    return (out / peak) * 0.55


def main() -> None:
    t_long = np.linspace(0, 12.0, int(SR * 12.0), endpoint=False)
    # Ocean abyssal swell
    ocean = _lowpass_noise(12.0, 0.015, 1) * (0.65 + 0.35 * np.sin(2 * np.pi * t_long / 6.0))
    _write_wav(SFX_DIR / "ocean" / "deep_ocean_01.wav", ocean)
    # Rain canopy mist
    rain = _lowpass_noise(12.0, 0.14, 2) * (0.85 + 0.15 * np.sin(2 * np.pi * t_long / 4.0))
    _write_wav(SFX_DIR / "rain" / "jungle_rain_01.wav", rain)
    # Wind ridge breeze
    wind = _lowpass_noise(12.0, 0.03, 3) * (0.55 + 0.45 * np.sin(2 * np.pi * t_long / 8.0))
    _write_wav(SFX_DIR / "wind" / "forest_wind_01.wav", wind)
    # Deep cavern / space drone texture (non-musical low rumble)
    space = _lowpass_noise(12.0, 0.008, 4) * (0.75 + 0.25 * np.sin(2 * np.pi * t_long / 10.0))
    _write_wav(SFX_DIR / "space" / "abyss_hum_01.wav", space)
    # Transition whoosh (0.5s)
    t_w = np.linspace(0, 0.5, int(SR * 0.5), endpoint=False)
    env = np.sin(np.pi * t_w / 0.5) ** 2
    whoosh = _lowpass_noise(0.5, 0.09, 5) * env * 0.8
    _write_wav(SFX_DIR / "whoosh" / "scene_whoosh_01.wav", whoosh)
    print("[sfx] Generated all ambient SFX WAV assets.")


if __name__ == "__main__":
    main()
