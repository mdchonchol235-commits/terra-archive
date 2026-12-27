"""1920x1080 Thumbnail Generator with 10-day Anti-Repetition Guard & central 60% safe-zone."""
from __future__ import annotations

import hashlib
import textwrap
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from engine.config import FONTS_DIR
from engine.db import load_recent_thumbnails, save_recent_thumbnail
from engine.media_fetcher import create_fallback_plate, fetch_pixabay_photo, generate_cf_flux_image


def _load_font(size: int, lang: str = "en") -> ImageFont.FreeTypeFont:
    candidates: List[str] = []
    if lang == "ja":
        candidates = [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        ]
    elif lang == "ko":
        candidates = [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        ]
    else:
        candidates = [
            str(FONTS_DIR / "Montserrat-ExtraBold.ttf"),
            "/usr/share/fonts/truetype/montserrat/Montserrat-ExtraBold.ttf",
            "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _bg_hash(img_path: Path) -> str:
    return hashlib.sha256(img_path.read_bytes()).hexdigest()[:24]


def generate_thumbnail(
    prompt: str,
    headline: str,
    out_path: Path,
    lang: str = "en",
    realm: str = "deep_sea",
) -> Tuple[Path, str]:
    """Generate 1920x1080 thumbnail with Anti-Repetition Guard and central safe-zone (1140px at x=960)."""
    recent = load_recent_thumbnails(days=10, max_items=10)
    used_hashes = {r.get("bg_hash") for r in recent if r.get("bg_hash")}
    used_headlines = {str(r.get("headline", "")).lower().strip() for r in recent}

    # Shorten headline to 2-4 punchy words
    words = [w for w in headline.strip().split() if w]
    short_headline = " ".join(words[:4]).upper() if lang not in ("ja", "ko") else headline.strip()[:14]
    if short_headline.lower() in used_headlines and len(words) > 2:
        short_headline = " ".join(words[:3]).upper()

    tmp_bg = out_path.with_suffix(".bg.jpg")
    bg_path: Optional[Path] = None

    for attempt in range(3):
        varied_prompt = prompt if attempt == 0 else f"{prompt}, alternative camera angle {attempt + 1}, dramatic lighting"
        cand = generate_cf_flux_image(varied_prompt, tmp_bg, 1920, 1080)
        if not cand:
            cand = fetch_pixabay_photo(f"{realm} nature mystery", tmp_bg, 1920, 1080)
        if not cand:
            cand = create_fallback_plate(varied_prompt, tmp_bg, 1920, 1080)
        h = _bg_hash(cand)
        if h not in used_hashes or attempt == 2:
            bg_path = cand
            break

    assert bg_path is not None
    final_hash = _bg_hash(bg_path)

    img = Image.open(bg_path).convert("RGBA")
    img = ImageEnhance.Contrast(img).enhance(1.18)
    img = ImageEnhance.Color(img).enhance(1.15)

    # Cinematic dark vignette for high-contrast central typography
    overlay = Image.new("RGBA", (1920, 1080), (6, 13, 20, 95))
    draw_ov = ImageDraw.Draw(overlay)
    draw_ov.rectangle((390, 260, 1530, 820), fill=(6, 13, 20, 110))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    # Central ~60% Safe-Zone: width 1140px centered at x=960 -> [390..1530]
    font_size = 136 if lang not in ("ja", "ko") else 112
    font = _load_font(font_size, lang)

    wrapped = textwrap.wrap(short_headline, width=12 if lang not in ("ja", "ko") else 8)[:2]
    while wrapped:
        max_w = max(draw.textbbox((0, 0), ln, font=font)[2] for ln in wrapped)
        if max_w <= 1080 or font_size <= 64:
            break
        font_size -= 10
        font = _load_font(font_size, lang)

    line_heights = [draw.textbbox((0, 0), ln, font=font)[3] for ln in wrapped]
    total_h = sum(line_heights) + max(0, (len(wrapped) - 1) * 24)
    y = (1080 - total_h) // 2

    for idx, ln in enumerate(wrapped):
        bbox = draw.textbbox((0, 0), ln, font=font)
        tw = bbox[2] - bbox[0]
        x = 960 - tw // 2
        # Soft drop shadow
        draw.text((x + 6, y + 6), ln, font=font, fill=(0, 0, 0, 210))
        # Alternate crisp white and antique gold for visual punch
        fill_color = (245, 247, 250, 255) if idx == 0 else (212, 175, 55, 255)
        draw.text((x, y), ln, font=font, fill=fill_color, stroke_width=6, stroke_fill=(6, 13, 20, 255))
        y += line_heights[idx] + 24

    # Subtle accent bar inside safe-zone
    draw.rectangle((760, 1080 - 150, 1160, 1080 - 140), fill=(0, 229, 255, 230))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, format="JPEG", quality=92)
    tmp_bg.unlink(missing_ok=True)

    save_recent_thumbnail(final_hash, prompt, short_headline, lang=lang)
    return out_path, final_hash
