"""Video composer using ffmpeg: Ken Burns motion, xfade 0.35s, Top Hook banner + Era badge, ASS karaoke, watermark."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List

from PIL import Image, ImageDraw, ImageFont

from engine.config import FONTS_DIR, WATERMARK_PATH
from engine.voice_synthesizer import probe_duration


def _load_overlay_font(size: int, lang: str = "en") -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if lang in ("ja", "ko") else "",
        str(FONTS_DIR / "Montserrat-Bold.ttf"),
        "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    for path in candidates:
        if path and Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_short_overlay_png(
    hook_banner: str,
    era_badge: str,
    out_png: Path,
    width: int = 1080,
    height: int = 1920,
    lang: str = "en",
) -> Path:
    """Create transparent RGBA overlay containing Top Hook banner & Era/Realm badge."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Era / Realm badge (top pill)
    badge_text = (era_badge or "TERRA ARCHIVE").strip().upper()[:28]
    badge_font = _load_overlay_font(30, lang)
    b_box = draw.textbbox((0, 0), badge_text, font=badge_font)
    bw = b_box[2] - b_box[0] + 44
    bh = b_box[3] - b_box[1] + 24
    bx = (width - bw) // 2
    by = 110
    draw.rounded_rectangle(
        (bx, by, bx + bw, by + bh),
        radius=bh // 2,
        fill=(6, 13, 20, 210),
        outline=(212, 175, 55, 235),
        width=3,
    )
    draw.text((bx + 22, by + 9), badge_text, font=badge_font, fill=(212, 175, 55, 255))

    # Top Hook Banner
    hook_text = (hook_banner or "").strip()[:48]
    if hook_text:
        hook_font = _load_overlay_font(46, lang)
        h_box = draw.textbbox((0, 0), hook_text, font=hook_font)
        hw = min(width - 80, h_box[2] - h_box[0] + 56)
        hh = h_box[3] - h_box[1] + 34
        hx = (width - hw) // 2
        hy = by + bh + 22
        draw.rounded_rectangle(
            (hx, hy, hx + hw, hy + hh),
            radius=16,
            fill=(6, 13, 20, 200),
            outline=(0, 229, 255, 210),
            width=2,
        )
        tx = (width - (h_box[2] - h_box[0])) // 2
        draw.text((tx, hy + 13), hook_text, font=hook_font, fill=(245, 247, 250, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png


def compose_video(
    image_paths: List[Path],
    scene_durations: List[float],
    mixed_audio: Path,
    ass_path: Path,
    out_mp4: Path,
    width: int,
    height: int,
    fps: int,
    video_type: str = "short",
    hook_banner: str = "",
    era_badge: str = "",
    lang: str = "en",
) -> Path:
    """Render MP4 with subtle Ken Burns zoom, xfade 0.35s, watermark, ASS karaoke, and pre-upload validation."""
    work_dir = out_mp4.parent
    work_dir.mkdir(parents=True, exist_ok=True)
    fade_d = 0.35

    clip_paths: List[Path] = []
    for idx, (img_p, dur) in enumerate(zip(image_paths, scene_durations)):
        clip_dur = max(1.0, dur + (fade_d if idx < len(image_paths) - 1 else 0.0))
        frames = max(1, int(round(clip_dur * fps)))
        clip_out = work_dir / f"clip_{idx:03d}.mp4"
        zoom_expr = "min(zoom+0.0008,1.12)" if idx % 2 == 0 else "if(eq(on,1),1.12,max(1.0,zoom-0.0008))"
        vf = (
            f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2},"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps},"
            f"format=yuv420p"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(img_p),
                "-vf",
                vf,
                "-t",
                f"{clip_dur:.3f}",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-an",
                str(clip_out),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        clip_paths.append(clip_out)

    # Concatenate with xfade (0.35s) for Shorts / short sequences; fallback concat for very long deep-dives
    base_video = work_dir / "base_concat.mp4"
    if len(clip_paths) == 1:
        base_video.write_bytes(clip_paths[0].read_bytes())
    elif len(clip_paths) <= 18:
        inputs: List[str] = []
        for cp in clip_paths:
            inputs += ["-i", str(cp)]
        xf_parts: List[str] = []
        prev = "[0:v]"
        offset = max(0.2, scene_durations[0])
        for i in range(1, len(clip_paths)):
            out_lbl = f"[v{i}]"
            xf_parts.append(
                f"{prev}[{i}:v]xfade=transition=fade:duration={fade_d}:offset={offset:.3f}{out_lbl}"
            )
            prev = out_lbl
            offset += max(0.2, scene_durations[i])
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                *inputs,
                "-filter_complex",
                ";".join(xf_parts),
                "-map",
                prev,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(fps),
                str(base_video),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        clist = work_dir / "clips.txt"
        with open(clist, "w", encoding="utf-8") as f:
            for cp in clip_paths:
                f.write(f"file '{cp.as_posix()}'\n")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(clist),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                str(base_video),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    # Final pass: optional Short Top Hook overlay + watermark + ASS karaoke subtitles + mixed audio
    inputs = ["-i", str(base_video), "-i", str(mixed_audio)]
    filter_parts: List[str] = []
    current_v = "[0:v]"
    next_in = 2

    if video_type == "short" and (hook_banner or era_badge):
        ov_png = work_dir / "short_overlay.png"
        build_short_overlay_png(hook_banner, era_badge, ov_png, width, height, lang=lang)
        inputs += ["-i", str(ov_png)]
        filter_parts.append(f"{current_v}[{next_in}:v]overlay=0:0[vov]")
        current_v = "[vov]"
        next_in += 1

    if WATERMARK_PATH.exists():
        inputs += ["-i", str(WATERMARK_PATH)]
        wm_w = 130 if height > width else 110
        wm_x = f"W-w-36"
        wm_y = f"H-h-{'260' if height > width else '36'}"
        filter_parts.append(
            f"[{next_in}:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa=0.52[wm]"
        )
        filter_parts.append(f"{current_v}[wm]overlay={wm_x}:{wm_y}[vwm]")
        current_v = "[vwm]"
        next_in += 1

    if ass_path.exists():
        escaped_ass = ass_path.as_posix().replace(":", "\\:")
        filter_parts.append(f"{current_v}ass='{escaped_ass}'[vfinal]")
        current_v = "[vfinal]"
    else:
        filter_parts.append(f"{current_v}null[vfinal]")
        current_v = "[vfinal]"

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        current_v,
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Clean up intermediate clips to protect disk space
    for cp in clip_paths:
        cp.unlink(missing_ok=True)
    base_video.unlink(missing_ok=True)

    # Pre-upload integrity & duration check
    verify_mp4(out_mp4, video_type)
    return out_mp4


def verify_mp4(mp4_path: Path, video_type: str) -> float:
    if not mp4_path.exists() or mp4_path.stat().st_size < 100_000:
        raise RuntimeError(f"Rendered MP4 missing or too small: {mp4_path}")
    dur = probe_duration(mp4_path)
    if dur < 10.0:
        raise RuntimeError(f"Rendered MP4 duration too short ({dur:.1f}s): {mp4_path}")
    if video_type == "short" and dur > 90.0:
        print(f"[composer] Warning: Short duration {dur:.1f}s slightly over 80s")
    return dur
