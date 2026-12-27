"""Live health audit across all 7 YouTube channels, 7 Facebook pages, Supabase, and Telegram."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from engine.config import (
    FB_APP_ID,
    FB_APP_SECRET,
    FB_GRAPH_VERSION,
    LANGUAGE_ORDER,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
    TELEGRAM_BOT_TOKEN,
    YOUTUBE_CLIENT_ID,
    YOUTUBE_CLIENT_SECRET,
    get_channel,
    get_fb_credentials,
    get_youtube_refresh_token,
)


def main() -> int:
    report = {"youtube": {}, "facebook": {}, "supabase": False, "telegram": False}

    for lang in LANGUAGE_ORDER:
        ch = get_channel(lang)
        rt = get_youtube_refresh_token(lang)
        try:
            creds = Credentials(
                token=None,
                refresh_token=rt,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=YOUTUBE_CLIENT_ID,
                client_secret=YOUTUBE_CLIENT_SECRET,
            )
            creds.refresh(Request())
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet,brandingSettings", "mine": "true"},
                headers={"Authorization": f"Bearer {creds.token}"},
                timeout=20,
            )
            item = (r.json().get("items") or [{}])[0]
            report["youtube"][lang] = {
                "ok": r.ok and bool(item.get("id")),
                "title": item.get("snippet", {}).get("title"),
                "country": item.get("brandingSettings", {}).get("channel", {}).get("country"),
            }
        except Exception as exc:
            report["youtube"][lang] = {"ok": False, "error": str(exc)[:120]}

        page_id, ptok = get_fb_credentials(lang)
        try:
            dbg = requests.get(
                f"https://graph.facebook.com/{FB_GRAPH_VERSION}/debug_token",
                params={"input_token": ptok, "access_token": f"{FB_APP_ID}|{FB_APP_SECRET}"},
                timeout=20,
            ).json().get("data", {})
            report["facebook"][lang] = {
                "ok": bool(dbg.get("is_valid")) and dbg.get("expires_at") == 0,
                "page_id": page_id,
                "expires_at": dbg.get("expires_at"),
                "name": ch["name"],
            }
        except Exception as exc:
            report["facebook"][lang] = {"ok": False, "error": str(exc)[:120]}

    if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
        try:
            sr = requests.get(
                f"{SUPABASE_URL}/rest/v1/videos?select=id&limit=1",
                headers={
                    "apikey": SUPABASE_SERVICE_ROLE_KEY,
                    "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                },
                timeout=15,
            )
            report["supabase"] = sr.ok
        except Exception:
            report["supabase"] = False

    if TELEGRAM_BOT_TOKEN:
        try:
            tr = requests.get(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getMe", timeout=15)
            report["telegram"] = tr.ok and tr.json().get("ok", False)
        except Exception:
            report["telegram"] = False

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
