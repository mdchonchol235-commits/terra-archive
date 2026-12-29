"""Central configuration for Terra Archive."""
from __future__ import annotations

import json
import os
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Dict, List, Tuple
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config" / "channels.json"
DATA_DIR = ROOT_DIR / "data"
ASSETS_DIR = ROOT_DIR / "assets"
SFX_DIR = ROOT_DIR / "sfx"
FONTS_DIR = ROOT_DIR / "fonts"
TEMP_DIR = ROOT_DIR / "temp"
OUTPUT_DIR = ROOT_DIR / "output"
LOCAL_DB_PATH = DATA_DIR / "local_db.json"
RECENT_THUMBNAILS_PATH = DATA_DIR / "recent_thumbnails.json"
WATERMARK_PATH = ASSETS_DIR / "watermark.png"

for _d in (DATA_DIR, ASSETS_DIR, SFX_DIR, FONTS_DIR, TEMP_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Feature flags (strict rules)
ENABLE_YOUTUBE_AUTO_COMMENT = False
ENABLE_FACEBOOK_AUTO_COMMENT = True
ENABLE_MUSIC = False  # 100% music-free, pure natural ambient SFX documentary
YOUTUBE_CATEGORY_ID = "27"  # Education / Documentary

# Model chain
GEMINI_MODELS: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
]

# Cloudflare Flux image model
CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"
CF_IMAGE_STEPS = 4

# API credentials (loaded strictly from environment / GitHub Secrets)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "").strip()
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
YOUTUBE_CLIENT_ID = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
FB_APP_ID = os.getenv("FB_APP_ID", "").strip()
FB_APP_SECRET = os.getenv("FB_APP_SECRET", "").strip()
FB_GRAPH_VERSION = "v21.0"

# Execution order (East -> West)
LANGUAGE_ORDER: List[str] = ["ja", "ko", "de", "fr", "pt", "es", "en"]

# Auto-DST native publish slots (local country time)
NATIVE_PUBLISH_SLOTS: Dict[str, Dict[str, str]] = {
    "ja": {"tz": "Asia/Tokyo", "short_1": "10:00", "short_2": "15:00", "long": "20:00"},
    "ko": {"tz": "Asia/Seoul", "short_1": "10:30", "short_2": "15:30", "long": "20:30"},
    "de": {"tz": "Europe/Berlin", "short_1": "09:00", "short_2": "14:00", "long": "19:30"},
    "fr": {"tz": "Europe/Paris", "short_1": "09:30", "short_2": "14:30", "long": "20:00"},
    "pt": {"tz": "America/Sao_Paulo", "short_1": "08:30", "short_2": "13:30", "long": "19:30"},
    "es": {"tz": "America/Mexico_City", "short_1": "08:30", "short_2": "13:30", "long": "19:00"},
    "en": {"tz": "America/New_York", "short_1": "09:00", "short_2": "14:00", "long": "19:30"},
}

# Video specifications
VIDEO_SPECS = {
    "short": {
        "width": 1080,
        "height": 1920,
        "fps": 60,
        "min_duration": 40,
        "max_duration": 80,
        "target_duration": 55,
        "word_range": (95, 115),
        "scene_range": (10, 12),
    },
    "medium": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "min_duration": 480,
        "max_duration": 720,
        "target_duration": 600,
        "word_range": (1200, 1800),
        "scene_range": (24, 36),
    },
    "deep_dive": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "min_duration": 1800,
        "max_duration": 2400,
        "target_duration": 2000,
        "word_range": (4500, 6000),
        "scene_range": (60, 84),
    },
}

DHAKA_TZ = ZoneInfo("Asia/Dhaka")
UTC_TZ = ZoneInfo("UTC")


def load_channels_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def get_channel(lang: str) -> dict:
    cfg = load_channels_config()
    if lang not in cfg["channels"]:
        raise KeyError(f"Unknown language: {lang}")
    return cfg["channels"][lang]


def get_youtube_refresh_token(lang: str) -> str:
    ch = get_channel(lang)
    return os.getenv(ch["youtube_token_env"], "").strip()


def get_fb_credentials(lang: str) -> Tuple[str, str]:
    ch = get_channel(lang)
    page_id = os.getenv(ch["fb_page_id_env"], "").strip() or ch.get("fb_page_id_default", "")
    token = os.getenv(ch["fb_token_env"], "").strip()
    return page_id, token


def compute_next_publish_time(lang: str, batch_slot: str, min_lead_minutes: int = 25) -> datetime:
    """Compute the next Auto-DST UTC publish time for a language/slot.

    If today's slot has passed or is < min_lead_minutes away, schedule for tomorrow's
    same fixed local slot.
    """
    spec = NATIVE_PUBLISH_SLOTS[lang]
    tz = ZoneInfo(spec["tz"])
    slot_key = "long" if batch_slot in ("medium", "deep_dive", "long") else batch_slot
    hh_mm = spec.get(slot_key, spec["short_1"])
    hour, minute = map(int, hh_mm.split(":"))

    now_local = datetime.now(tz)
    candidate = datetime.combine(now_local.date(), time(hour, minute), tzinfo=tz)
    if candidate < now_local + timedelta(minutes=min_lead_minutes):
        candidate = datetime.combine(now_local.date() + timedelta(days=1), time(hour, minute), tzinfo=tz)
    return candidate.astimezone(UTC_TZ)


def format_dhaka_time(dt_utc: datetime) -> str:
    """Format a UTC datetime strictly in Asia/Dhaka using আজ/কাল (no leading zero on hour)."""
    now_dhaka = datetime.now(DHAKA_TZ).date()
    dt_dhaka = dt_utc.astimezone(DHAKA_TZ)
    day_diff = (dt_dhaka.date() - now_dhaka).days
    if day_diff == 0:
        day_label = "আজ"
    elif day_diff == 1:
        day_label = "কাল"
    else:
        day_label = dt_dhaka.strftime("%d %b")
    hour_12 = dt_dhaka.strftime("%I").lstrip("0") or "12"
    minute = dt_dhaka.strftime("%M")
    ampm = dt_dhaka.strftime("%p")
    return f"{day_label} {hour_12}:{minute} {ampm}"
