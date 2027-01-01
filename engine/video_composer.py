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
    """Create sleek, auto-shrinking transparent RGBA overlay strictly inside mobile safe zones."""
    import textwrap

    is_cjk = lang in ("ja", "ko")
    max_safe_w = width - 160  # >= 80px safe margin on both sides for mobile UI

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Era / Realm badge (strict character limit + auto-shrink font)
    badge_limit = 10 if is_cjk else 20
    badge_text = (era_badge or "TERRA ARCHIVE").strip().upper()[:badge_limit]
    badge_size = 24
    badge_font = _load_overlay_font(badge_size, lang)
    while badge_size > 16:
        b_box = draw.textbbox((0, 0), badge_text, font=badge_font)
        if (b_box[2] - b_box[0]) <= max_safe_w - 40:
            break
        badge_size -= 2
        badge_font = _load_overlay_font(badge_size, lang)
    b_box = draw.textbbox((0, 0), badge_text, font=badge_font)
    bt_w, bt_h = b_box[2] - b_box[0], b_box[3] - b_box[1]
    bw = min(max_safe_w, bt_w + 40)
    bh = bt_h + 20
    bx = (width - bw) // 2
    by = 96
    draw.rounded_rectangle(
        (bx, by, bx + bw, by + bh),
        radius=bh // 2,
        fill=(6, 13, 20, 205),
        outline=(212, 175, 55, 235),
        width=2,
    )
    draw.text(
        ((width - bt_w) // 2 - b_box[0], by + (bh - bt_h) // 2 - b_box[1]),
        badge_text,
        font=badge_font,
        fill=(212, 175, 55, 255),
    )

    # Concise Top Hook Banner (strict char limit, 2-line wrap, auto-shrink font so NEVER clips)
    hook_limit = 16 if is_cjk else 34
    hook_text = (hook_banner or "").strip()[:hook_limit]
    if hook_text:
        wrap_w = 10 if is_cjk else 20
        h_lines = textwrap.wrap(hook_text, width=wrap_w)[:2]
        hook_size = 34 if not is_cjk else 30
        hook_font = _load_overlay_font(hook_size, lang)
        while hook_size > 20:
            line_boxes = [draw.textbbox((0, 0), ln, font=hook_font) for ln in h_lines]
            if max((b[2] - b[0]) for b in line_boxes) <= max_safe_w - 52:
                break
            hook_size -= 2
            hook_font = _load_overlay_font(hook_size, lang)
        line_boxes = [draw.textbbox((0, 0), ln, font=hook_font) for ln in h_lines]
        max_lw = max((b[2] - b[0]) for b in line_boxes)
        total_lh = sum((b[3] - b[1]) for b in line_boxes) + max(0, (len(h_lines) - 1) * 10)
        hw = min(max_safe_w, max_lw + 52)
        hh = total_lh + 28
        hx = (width - hw) // 2
        hy = by + bh + 18
        draw.rounded_rectangle(
            (hx, hy, hx + hw, hy + hh),
            radius=14,
            fill=(6, 13, 20, 205),
            outline=(0, 229, 255, 205),
            width=2,
        )
        cy = hy + 14
        for ln, bb in zip(h_lines, line_boxes):
            lw = bb[2] - bb[0]
            lh = bb[3] - bb[1]
            draw.text(((width - lw) // 2 - bb[0], cy - bb[1]), ln, font=hook_font, fill=(245, 247, 250, 255))
            cy += lh + 10

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png


LOCALIZED_CTAS = {
    "en": "Comment below • Next episode soon",
    "es": "Comenta abajo • Próximo episodio pronto",
    "de": "Kommentiere • Nächste Folge bald",
    "fr": "Commentez • Prochain épisode bientôt",
    "pt": "Comente • Próximo episódio em breve",
    "ja": "コメントで教えてください • 次回もお楽しみに",
    "ko": "댓글로 알려주세요 • 다음 편도 기대하세요",
}


def build_cta_overlay_png(
    lang: str,
    out_png: Path,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Create sleek dark-scrim end-card CTA badge strictly inside safe margins."""
    is_vertical = height > width
    is_cjk = lang in ("ja", "ko")
    cta_text = LOCALIZED_CTAS.get(lang, LOCALIZED_CTAS["en"])
    max_w = int(width * 0.78)

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_size = (28 if not is_cjk else 26) if is_vertical else (30 if not is_cjk else 28)
    font = _load_overlay_font(font_size, lang)
    while font_size > 18:
        bb = draw.textbbox((0, 0), cta_text, font=font)
        if (bb[2] - bb[0]) <= max_w - 48:
            break
        font_size -= 2
        font = _load_overlay_font(font_size, lang)

    bb = draw.textbbox((0, 0), cta_text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw = min(max_w, tw + 56)
    bh = th + 30
    bx = (width - bw) // 2
    # Position cleanly above bottom subtitles/controls (vertical: 64% height, horizontal: 76% height)
    by = int(height * (0.64 if is_vertical else 0.76))

    draw.rounded_rectangle(
        (bx, by, bx + bw, by + bh),
        radius=bh // 2,
        fill=(6, 13, 20, 222),
        outline=(212, 175, 55, 240),
        width=3,
    )
    draw.text(
        ((width - tw) // 2 - bb[0], by + (bh - th) // 2 - bb[1]),
        cta_text,
        font=font,
        fill=(248, 250, 252, 255),
    )

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png


def _build_dynamic_shots(image_paths: List[Path], scene_durations: List[float], video_type: str):
    """Split scenes exceeding max hold (3.5s short / 5.5s long) into dynamic micro-shots."""
    max_hold = 3.5 if video_type == "short" else 5.5
    shots: List[tuple[Path, float, int]] = []
    shot_idx = 0
    for img_p, dur in zip(image_paths, scene_durations):
        d = max(1.0, float(dur))
        n_parts = max(1, int((d + max_hold - 0.01) // max_hold))
        part_d = d / n_parts
        for _ in range(n_parts):
            shots.append((img_p, part_d, shot_idx))
            shot_idx += 1
    return shots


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
    """Render MP4 with dynamic shot pacing, xfade 0.35s, dark-scrim TA badge, CTA closer & safe-zone ASS."""
    work_dir = out_mp4.parent
    work_dir.mkdir(parents=True, exist_ok=True)
    fade_d = 0.35

    # Subdivide long static holds so Shorts <= 3.5s/shot and Long-form <= 5.5s/shot
    shots = _build_dynamic_shots(image_paths, scene_durations, video_type)
    shot_durations = [s[1] for s in shots]
    total_dur = sum(shot_durations)

    clip_paths: List[Path] = []
    for idx, (img_p, dur, style_idx) in enumerate(shots):
        clip_dur = max(1.0, dur + (fade_d if idx < len(shots) - 1 else 0.0))
        frames = max(1, int(round(clip_dur * fps)))
        clip_out = work_dir / f"clip_{idx:03d}.mp4"
        mode = style_idx % 4
        if mode == 0:
            zoom_expr = "min(zoom+0.0012,1.14)"
            x_expr, y_expr = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        elif mode == 1:
            zoom_expr = "if(eq(on,1),1.14,max(1.0,zoom-0.0012))"
            x_expr, y_expr = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        elif mode == 2:
            zoom_expr = "1.10"
            x_expr = "min(iw-iw/zoom,(on/max(1,240))*(iw-iw/zoom))"
            y_expr = "ih/2-(ih/zoom/2)"
        else:
            zoom_expr = "1.10"
            x_expr = "max(0,(iw-iw/zoom)*(1-on/max(1,240)))"
            y_expr = "ih/2-(ih/zoom/2)"

        vf = (
            f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2},"
            f"zoompan=z='{zoom_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps},"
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
        offset = max(0.2, shot_durations[0])
        for i in range(1, len(clip_paths)):
            out_lbl = f"[v{i}]"
            xf_parts.append(
                f"{prev}[{i}:v]xfade=transition=fade:duration={fade_d}:offset={offset:.3f}{out_lbl}"
            )
            prev = out_lbl
            offset += max(0.2, shot_durations[i])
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
        # Create a sleek dark-scrim TA badge so it stays crisp and NEVER sits under FB/YT right-side icons
        is_vertical = height > width
        wm_size = 86 if is_vertical else 96
        wm_scrim_path = work_dir / "ta_badge_scrim.png"
        badge_canvas = Image.new("RGBA", (wm_size + 16, wm_size + 16), (0, 0, 0, 0))
        bd = ImageDraw.Draw(badge_canvas)
        bd.ellipse(
            (0, 0, wm_size + 15, wm_size + 15),
            fill=(6, 13, 20, 175),
            outline=(212, 175, 55, 195),
            width=2,
        )
        wm_img = Image.open(WATERMARK_PATH).convert("RGBA").resize((wm_size, wm_size), Image.Resampling.LANCZOS)
        badge_canvas.alpha_composite(wm_img, (8, 8))
        badge_canvas.save(wm_scrim_path, format="PNG")

        inputs += ["-i", str(wm_scrim_path)]
        if is_vertical:
            # Top-left safe corner (aligned cleanly with top Era badge; clears right icons & bottom Follow bar)
            wm_x, wm_y = "48", "92"
        else:
            # Top-left safe corner for long-form (clears bottom scrub bar & right branding/controls)
            wm_x, wm_y = "44", "40"
        filter_parts.append(f"[{next_in}:v]format=rgba,colorchannelmixer=aa=0.88[wm]")
        filter_parts.append(f"{current_v}[wm]overlay={wm_x}:{wm_y}[vwm]")
        current_v = "[vwm]"
        next_in += 1

    # End-card localized CTA closer: last 4.0s (Shorts 3-5s) or last 6.5s (Long-form 5-8s)
    cta_window = 4.0 if video_type == "short" else 6.5
    cta_start = max(0.0, total_dur - cta_window)
    cta_png = work_dir / f"cta_{lang}.png"
    build_cta_overlay_png(lang, cta_png, width, height)
    inputs += ["-i", str(cta_png)]
    filter_parts.append(f"{current_v}[{next_in}:v]overlay=0:0:enable='gte(t,{cta_start:.2f})'[vcta]")
    current_v = "[vcta]"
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
