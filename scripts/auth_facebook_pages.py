"""Exchange a Graph API Explorer user token into never-expiring permanent Facebook Page tokens."""
from __future__ import annotations

import os
import requests

GRAPH = "https://graph.facebook.com/v21.0"


def main() -> None:
    app_id = os.getenv("FB_APP_ID") or input("FB_APP_ID: ").strip()
    app_secret = os.getenv("FB_APP_SECRET") or input("FB_APP_SECRET: ").strip()
    short_tok = input("Short-lived User Access Token: ").strip()

    ll = requests.get(
        f"{GRAPH}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_tok,
        },
        timeout=30,
    )
    ll.raise_for_status()
    ll_tok = ll.json()["access_token"]

    pages = requests.get(
        f"{GRAPH}/me/accounts",
        params={"fields": "id,name,access_token", "limit": 50, "access_token": ll_tok},
        timeout=30,
    )
    pages.raise_for_status()

    for p in pages.json().get("data", []):
        dbg = requests.get(
            f"{GRAPH}/debug_token",
            params={"input_token": p["access_token"], "access_token": f"{app_id}|{app_secret}"},
            timeout=30,
        ).json().get("data", {})
        print(
            f"{p['name']} | ID={p['id']} | valid={dbg.get('is_valid')} | expires_at={dbg.get('expires_at')} | scopes={','.join(dbg.get('scopes', []))}"
        )


if __name__ == "__main__":
    main()
