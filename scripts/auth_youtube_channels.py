"""Interactive OAuth helper to authorize all 7 YouTube channels with permanent refresh tokens."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from engine.config import YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET

SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

TARGETS = [
    ("en", "YOUTUBE_REFRESH_TOKEN", "Terra Archive"),
    ("es", "YOUTUBE_REFRESH_TOKEN_ES", "Terra Archive Español"),
    ("pt", "YOUTUBE_REFRESH_TOKEN_PT", "Terra Archive Português"),
    ("fr", "YOUTUBE_REFRESH_TOKEN_FR", "Terra Archive Français"),
    ("de", "YOUTUBE_REFRESH_TOKEN_DE", "Terra Archive Deutsch"),
    ("ja", "YOUTUBE_REFRESH_TOKEN_JA", "Terra Archive 日本語"),
    ("ko", "YOUTUBE_REFRESH_TOKEN_KO", "Terra Archive 한국어"),
]


def main() -> None:
    cid = YOUTUBE_CLIENT_ID or input("YOUTUBE_CLIENT_ID: ").strip()
    csec = YOUTUBE_CLIENT_SECRET or input("YOUTUBE_CLIENT_SECRET: ").strip()
    client_config = {
        "installed": {
            "client_id": cid,
            "client_secret": csec,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }
    for lang, env_key, label in TARGETS:
        print(f"\n=== Authorize [{lang}] {label} ({env_key}) ===")
        flow = InstalledAppFlow.from_client_config(client_config, scopes=SCOPES)
        creds = flow.run_local_server(port=0, access_type="offline", prompt="consent select_account")
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        info = yt.channels().list(part="snippet", mine=True).execute()
        item = (info.get("items") or [{}])[0]
        print(f"Channel: {item.get('snippet', {}).get('title')} ({item.get('id')})")
        print(f"{env_key}={creds.refresh_token}")


if __name__ == "__main__":
    main()
