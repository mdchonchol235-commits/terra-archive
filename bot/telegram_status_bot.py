"""Standalone Telegram status bot supporting /check and /chack."""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import requests

from engine.config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from scripts.live_status_checker import main as run_check


def send(chat_id: str, text: str) -> None:
    requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        data={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
        timeout=20,
    )


def main() -> None:
    offset = 0
    print("[bot] Terra Archive status bot polling...")
    while True:
        try:
            r = requests.get(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates",
                params={"offset": offset, "timeout": 25},
                timeout=35,
            )
            for upd in r.json().get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or {}
                cid = str(msg.get("chat", {}).get("id", ""))
                txt = str(msg.get("text", "")).strip().lower()
                if cid == str(TELEGRAM_CHAT_ID) and txt in ("/check", "/chack", "/status"):
                    send(cid, "<b>Terra Archive</b> — Running live health check...")
                    run_check()
        except Exception as exc:
            print(f"[bot] Poll error: {exc}")
            time.sleep(5)


if __name__ == "__main__":
    main()
