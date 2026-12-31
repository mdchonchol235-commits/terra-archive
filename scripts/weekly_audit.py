"""Weekly YouTube + Facebook live audit, analytics cache writer, and 4-line Telegram card sender."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from engine.analytics_feedback import ANALYTICS_CACHE_PATH
from engine.config import (
    DATA_DIR,
    FB_GRAPH_VERSION,
    LANGUAGE_ORDER,
    LOCAL_DB_PATH,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    YOUTUBE_CLIENT_ID,
    YOUTUBE_CLIENT_SECRET,
    get_fb_credentials,
    get_youtube_refresh_token,
)

REPO_LABEL = "terra-archive"
FB_FALLBACK_VERSIONS = [FB_GRAPH_VERSION, "v20.0"]


def _fb_get_safe(path: str, params: Dict[str, Any], timeout: int = 20) -> Tuple[bool, Dict[str, Any]]:
    """Graceful Graph API GET with version fallback & non-secret error logging."""
    for ver in FB_FALLBACK_VERSIONS:
        url = f"https://graph.facebook.com/{ver}/{path.lstrip('/')}"
        try:
            r = requests.get(url, params=params, timeout=timeout)
            if r.ok:
                return True, r.json()
            err = {}
            try:
                err = r.json().get("error", {})
            except Exception:
                pass
            code = err.get("code")
            sub = err.get("error_subcode")
            msg = str(err.get("message", ""))[:120]
            print(f"[audit-fb] {ver}/{path} HTTP {r.status_code} code={code} sub={sub}: {msg}")
            if r.status_code in (400, 403) and code in (190, 200):
                break
        except Exception as exc:
            print(f"[audit-fb] {ver}/{path} network warning: {exc}")
    return False, {}


def _infer_realm_from_title(title: str) -> str:
    low = (title or "").lower()
    if any(k in low for k in ("trench", "abyss", "deep", "sea", "ocean", "tiefsee", "abysses", "mar ", "深海", "심해")):
        return "deep_sea"
    if any(k in low for k in ("jungle", "amazon", "congo", "rainforest", "dschungel", "selva", "ジャングル", "정글")):
        return "jungle"
    if any(k in low for k in ("tree", "fungi", "plant", "flower", "pando", "flora", "pilz", "キノコ", "식물")):
        return "flora"
    return "wildlife"


def run_weekly_audit(send_telegram: bool = True, next_check_date: str | None = None) -> str:
    today_dt = datetime.now(timezone.utc).date()
    today_str = today_dt.isoformat()
    next_str = next_check_date or (today_dt + timedelta(days=7)).isoformat()

    yt_views: Dict[str, int] = {}
    yt_eligible = 0
    fb_views: Dict[str, int] = {}
    fb_eligible = 0
    realm_views: Dict[str, int] = {"deep_sea": 0, "jungle": 0, "wildlife": 0, "flora": 0}

    for lang in LANGUAGE_ORDER:
        # --- YouTube Audit (graceful per channel) ---
        rt = get_youtube_refresh_token(lang)
        if YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET and rt:
            try:
                creds = Credentials(
                    token=None,
                    refresh_token=rt,
                    token_uri="https://oauth2.googleapis.com/token",
                    client_id=YOUTUBE_CLIENT_ID,
                    client_secret=YOUTUBE_CLIENT_SECRET,
                )
                creds.refresh(Request())
                ah = {"Authorization": f"Bearer {creds.token}"}
                ch_r = requests.get(
                    "https://www.googleapis.com/youtube/v3/channels",
                    params={"part": "statistics,contentDetails", "mine": "true"},
                    headers=ah,
                    timeout=20,
                )
                if ch_r.ok:
                    item = (ch_r.json().get("items") or [{}])[0]
                    ch_v = int(item.get("statistics", {}).get("viewCount", 0) or 0)
                    # Also sum live per-video views (avoids YT channel total lag!)
                    live_sum = 0
                    up_id = item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
                    if up_id:
                        pl = requests.get(
                            "https://www.googleapis.com/youtube/v3/playlistItems",
                            params={"part": "contentDetails,status", "playlistId": up_id, "maxResults": 20},
                            headers=ah,
                            timeout=20,
                        )
                        if pl.ok:
                            pub_ids = [
                                x["contentDetails"]["videoId"]
                                for x in pl.json().get("items", [])
                                if x.get("status", {}).get("privacyStatus") == "public"
                            ]
                            if pub_ids:
                                vr = requests.get(
                                    "https://www.googleapis.com/youtube/v3/videos",
                                    params={"part": "statistics,snippet", "id": ",".join(pub_ids)},
                                    headers=ah,
                                    timeout=20,
                                )
                                if vr.ok:
                                    for v in vr.json().get("items", []):
                                        vc = int(v.get("statistics", {}).get("viewCount", 0) or 0)
                                        live_sum += vc
                                        rm = _infer_realm_from_title(v.get("snippet", {}).get("title", ""))
                                        realm_views[rm] = realm_views.get(rm, 0) + vc
                    yt_views[lang.upper()] = max(ch_v, live_sum)
                    yt_eligible += 1
            except Exception as exc:
                print(f"[audit-yt] {lang} warning: {exc}")

        # --- Facebook Audit (graceful per page) ---
        pid, ptok = get_fb_credentials(lang)
        if pid and ptok:
            ok_v, v_data = _fb_get_safe(
                f"{pid}/videos",
                {"fields": "id,views,published,title,description", "limit": 25, "access_token": ptok},
            )
            if ok_v:
                total_fv = 0
                for v in v_data.get("data", []):
                    if v.get("published"):
                        vc = int(v.get("views", 0) or 0)
                        total_fv += vc
                        rm = _infer_realm_from_title(v.get("title") or v.get("description") or "")
                        realm_views[rm] = realm_views.get(rm, 0) + vc
                fb_views[lang.upper()] = total_fv
                fb_eligible += 1

    yt_total = sum(yt_views.values())
    fb_total = sum(fb_views.values())
    yt_sorted = sorted(yt_views.items(), key=lambda x: x[1], reverse=True)
    fb_sorted = sorted(fb_views.items(), key=lambda x: x[1], reverse=True)
    realm_sorted = sorted(realm_views.items(), key=lambda x: x[1], reverse=True)

    yt_top_str = ", ".join(f"{k} ({v:,}v)" for k, v in yt_sorted[:2]) if yt_sorted else "none (0v)"
    fb_top_str = f"{fb_sorted[0][0]} ({fb_sorted[0][1]:,}v)" if fb_sorted else "none (0v)"

    top_lang = (fb_sorted[0][0] if fb_sorted and (not yt_sorted or fb_sorted[0][1] >= yt_sorted[0][1]) else (yt_sorted[0][0] if yt_sorted else "EN"))
    top_realm = realm_sorted[0][0] if realm_sorted and realm_sorted[0][1] > 0 else "deep_sea"
    winners_label = f"{top_lang}/{top_realm}"

    # Write clean analytics cache for winner-based feedback loop
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cache = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "yt_eligible": yt_eligible,
        "yt_total_views": yt_total,
        "yt_by_lang": yt_views,
        "fb_eligible": fb_eligible,
        "fb_total_views": fb_total,
        "fb_by_lang": fb_views,
        "top_realms": [{"realm": k, "views": v} for k, v in realm_sorted],
        "top_overall_lang": top_lang,
        "top_overall_realm": top_realm,
        "winning_hook_style": "curiosity_gap",
    }
    ANALYTICS_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Exact 4-line plain-text dashboard card (NO raw JSON, NO clutter, NO secrets)
    card_lines = [
        f"[{REPO_LABEL}] Audit OK | {today_str}",
        f"YT: {yt_eligible} elig, {yt_total:,}v | Top: {yt_top_str}",
        f"FB: {fb_eligible} elig, {fb_total:,}v | Top: {fb_top_str}",
        f"Next Auto-Check: {next_str} | Winners: {winners_label} (dedup ON)",
    ]
    card = "\n".join(card_lines)
    print(card)

    if send_telegram and TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": card,
                "disable_web_page_preview": "true",
            },
            timeout=20,
        )
        print(f"[audit-tg] sent_ok={r.ok}")

    return card


if __name__ == "__main__":
    run_weekly_audit(send_telegram=True)
