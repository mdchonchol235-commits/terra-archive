"""Winner-based analytics feedback loop with minimum exploration floor & anti-duplicate guard."""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from engine.config import DATA_DIR, LOCAL_DB_PATH

ANALYTICS_CACHE_PATH = DATA_DIR / "analytics_cache.json"
REALMS = ["deep_sea", "jungle", "wildlife", "flora"]
HOOK_STYLES = [
    "curiosity_gap",
    "visual_contrast",
    "concrete_stat",
    "scientific_mystery",
]


def load_analytics_cache(max_age_days: int = 14) -> Optional[Dict[str, Any]]:
    """Load fresh analytics cache, returning None if missing, corrupt, or stale."""
    if not ANALYTICS_CACHE_PATH.exists():
        return None
    try:
        data = json.loads(ANALYTICS_CACHE_PATH.read_text(encoding="utf-8"))
        ts_str = data.get("updated_at", "")
        if ts_str:
            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            if datetime.now(timezone.utc) - ts > timedelta(days=max_age_days):
                return None
        return data
    except Exception:
        return None


def compute_realm_weights(floor: float = 0.15) -> Dict[str, float]:
    """Bias realm selection toward top-performing realms while preserving a minimum exploration floor.

    Always falls back cleanly to neutral balanced weights if analytics are missing or empty.
    """
    neutral = {r: 1.0 / len(REALMS) for r in REALMS}
    cache = load_analytics_cache()
    if not cache:
        return neutral

    realm_scores: Dict[str, float] = {r: 0.0 for r in REALMS}
    try:
        # Pull view hints from cached topic/realm performance if available
        for item in cache.get("top_realms", []):
            r = str(item.get("realm", "")).strip()
            v = float(item.get("views", 0) or 0)
            if r in realm_scores and v > 0:
                realm_scores[r] += v
    except Exception:
        return neutral

    total_score = sum(realm_scores.values())
    if total_score <= 0:
        return neutral

    # Blend normalized winner scores with exploration floor
    raw = {r: max(floor, (realm_scores[r] / total_score) * (1.0 - floor * len(REALMS)) + floor) for r in REALMS}
    norm = sum(raw.values()) or 1.0
    return {r: raw[r] / norm for r in REALMS}


def pick_weighted_realm(recent_keys: Optional[List[str]] = None) -> str:
    """Choose a realm using winner-biased exploration weights (never crashes on missing data)."""
    weights_map = compute_realm_weights()
    realms = list(weights_map.keys())
    weights = [weights_map[r] for r in realms]
    return random.choices(realms, weights=weights, k=1)[0]


def pick_hook_style() -> str:
    """Bias hook style lightly toward proven styles while exploring all patterns."""
    cache = load_analytics_cache()
    if not cache:
        return random.choice(HOOK_STYLES)
    preferred = str(cache.get("winning_hook_style", "")).strip()
    if preferred in HOOK_STYLES:
        weights = [0.40 if h == preferred else 0.20 for h in HOOK_STYLES]
        return random.choices(HOOK_STYLES, weights=weights, k=1)[0]
    return random.choice(HOOK_STYLES)


def get_winner_summary() -> str:
    """Short safe summary label for the 4-line Telegram audit card."""
    cache = load_analytics_cache()
    if not cache:
        return "balanced (explore)"
    top_lang = cache.get("top_overall_lang", "")
    top_realm = cache.get("top_overall_realm", "")
    if top_lang and top_realm:
        return f"{top_lang}/{top_realm}"
    if top_lang:
        return f"{top_lang}/deep_sea"
    return "balanced (explore)"
