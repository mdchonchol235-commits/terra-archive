"""Media fetcher: Cloudflare Flux-1-Schnell (steps=4) -> Pixabay (filtered) -> Procedural plate."""
from __future__ import annotations

import base64
import hashlib
import io
import re
from pathlib import Path
from typing import Optional

import requests
from PIL import Image, ImageDraw, ImageFilter

from engine.config import (
    CF_IMAGE_MODEL,
    CF_IMAGE_STEPS,
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    PIXABAY_API_KEY,
)

BAD_PIXABAY_TOKENS = {
    "logo",
    "watermark",
    "vector",
    "icon",
    "banner",
    "border",
    "frame",
    "mockup",
    "template",
    "illustration",
    "cartoon",
    "clipart",
    "text",
    "label",
    "sticker",
    "shutterstock",
    "getty",
    "adobe",
    "anime",
    "comic",
    "drawing",
    "sketch",
    "collage",
    "cutout",
    "2d",
    "double exposure",
    "split",
    "infographic",
    "chart",
    "graph",
    "diagram",
    "meme",
    "emoji",
    "screenshot",
    "office",
    "selfie",
    "car",
    "city",
    "smartphone",
}


def generate_cf_flux_image(prompt: str, out_path: Path, width: int = 1024, height: int = 576) -> Optional[Path]:
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/run/{CF_IMAGE_MODEL}"
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
    }
    safe_prompt = (
        f"{prompt}, single crisp photorealistic nature documentary photograph, authentic wildlife and Earth ecosystem, "
        f"dramatic natural lighting, sharp focus, clean single composition, "
        f"no text, no words, no letters, no watermark, no logos, no borders, "
        f"no 2D cutout, no cartoon, no illustration, no double exposure, no blurry double layer, no split screen, no collage"
    )
    payload = {"prompt": safe_prompt, "steps": CF_IMAGE_STEPS}
    import time as _time

    for attempt in range(3):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=75)
            if resp.status_code == 429:
                wait_s = 2.5 * (attempt + 1)
                print(f"[media] Cloudflare Flux 429 rate-limit; backing off {wait_s:.1f}s (attempt {attempt + 1}/3)")
                _time.sleep(wait_s)
                continue
            resp.raise_for_status()
            ctype = resp.headers.get("Content-Type", "")
            raw_bytes: Optional[bytes] = None
            if "image/" in ctype:
                raw_bytes = resp.content
            else:
                data = resp.json()
                b64 = data.get("result", {}).get("image")
                if b64:
                    raw_bytes = base64.b64decode(b64)
            if not raw_bytes:
                return None
            img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
            img = _cover_resize(img, width, height)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_path, format="JPEG", quality=92)
            _time.sleep(0.8)  # gentle pacing to avoid 429 bursts
            return out_path
        except Exception as exc:
            print(f"[media] Cloudflare Flux warning (attempt {attempt + 1}/3): {exc}")
            if attempt < 2:
                _time.sleep(2.0 * (attempt + 1))
    return None


def fetch_pixabay_photo(query: str, out_path: Path, width: int = 1024, height: int = 576) -> Optional[Path]:
    if not PIXABAY_API_KEY:
        return None
    clean_q = re.sub(r"[^a-zA-Z0-9\s]+", " ", query)
    words = [w for w in clean_q.split() if len(w) > 3][:4]
    search_term = " ".join(words) or "deep sea nature"
    orientation = "vertical" if height > width else "horizontal"
    try:
        resp = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": PIXABAY_API_KEY,
                "q": search_term,
                "image_type": "photo",
                "orientation": orientation,
                "safesearch": "true",
                "per_page": 15,
            },
            timeout=25,
        )
        resp.raise_for_status()
        hits = resp.json().get("hits", [])
        for hit in hits:
            tags = str(hit.get("tags", "")).lower()
            if any(bad in tags for bad in BAD_PIXABAY_TOKENS):
                continue
            img_url = hit.get("largeImageURL") or hit.get("webformatURL")
            if not img_url:
                continue
            ir = requests.get(img_url, timeout=25)
            ir.raise_for_status()
            img = Image.open(io.BytesIO(ir.content)).convert("RGB")
            img = _cover_resize(img, width, height)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            img.save(out_path, format="JPEG", quality=92)
            return out_path
    except Exception as exc:
        print(f"[media] Pixabay fallback warning: {exc}")
    return None


def create_fallback_plate(seed_text: str, out_path: Path, width: int = 1024, height: int = 576) -> Path:
    """Create a rich abyssal navy + bioluminescent cyan/emerald atmospheric fallback plate."""
    h = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    img = Image.new("RGB", (width, height), (6, 13, 20))
    draw = ImageDraw.Draw(img, "RGBA")
    accent = (0, 229, 255, 65) if h % 2 == 0 else (16, 185, 129, 65)
    cx = int(width * (0.25 + (h % 50) / 100.0))
    cy = int(height * (0.35 + ((h >> 8) % 30) / 100.0))
    for radius in (int(min(width, height) * 0.55), int(min(width, height) * 0.35), int(min(width, height) * 0.18)):
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=accent)
    img = img.filter(ImageFilter.GaussianBlur(radius=60))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="JPEG", quality=92)
    return out_path


def _cover_resize(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w, new_h = int(round(src_w * scale)), int(round(src_h * scale))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def fetch_scene_image(prompt: str, out_path: Path, width: int, height: int, fallback_query: str = "deep sea jungle") -> Path:
    res = generate_cf_flux_image(prompt, out_path, width, height)
    if res:
        return res
    res = fetch_pixabay_photo(fallback_query or prompt, out_path, width, height)
    if res:
        return res
    return create_fallback_plate(prompt, out_path, width, height)
