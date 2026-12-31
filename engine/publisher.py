"""Multi-platform publisher: YouTube Data API v3, Facebook Graph API v21.0, and clean HTML Telegram reports."""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from engine.config import (
    ENABLE_YOUTUBE_AUTO_COMMENT,
    FB_GRAPH_VERSION,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    YOUTUBE_CATEGORY_ID,
    YOUTUBE_CLIENT_ID,
    YOUTUBE_CLIENT_SECRET,
    format_dhaka_time,
    get_fb_credentials,
    get_youtube_refresh_token,
)
from engine.script_generator import sanitize_youtube_metadata

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def _get_youtube_service(lang: str):
    refresh_token = get_youtube_refresh_token(lang)
    if not YOUTUBE_CLIENT_ID or not YOUTUBE_CLIENT_SECRET or not refresh_token:
        raise RuntimeError(f"Missing YouTube OAuth credentials for '{lang}'")
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YOUTUBE_CLIENT_ID,
        client_secret=YOUTUBE_CLIENT_SECRET,
        scopes=YOUTUBE_SCOPES,
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def upload_to_youtube(
    lang: str,
    video_path: Path,
    title: str,
    description: str,
    tags: List[str],
    publish_at_utc: datetime,
    thumbnail_path: Optional[Path] = None,
    video_type: str = "short",
) -> Dict[str, Any]:
    yt = _get_youtube_service(lang)
    clean_title, clean_desc, clean_tags = sanitize_youtube_metadata(title, description, tags)

    # For Shorts, optionally ensure #Shorts in description only (not FB!)
    if video_type == "short" and "#shorts" not in clean_desc.lower():
        clean_desc = f"{clean_desc}\n\n#Shorts"[:4900]

    body = {
        "snippet": {
            "title": clean_title,
            "description": clean_desc,
            "tags": clean_tags,
            "categoryId": YOUTUBE_CATEGORY_ID,
            "defaultLanguage": lang,
            "defaultAudioLanguage": lang,
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_at_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = req.next_chunk()

    vid_id = response["id"]
    yt_url = f"https://youtube.com/shorts/{vid_id}" if video_type == "short" else f"https://youtu.be/{vid_id}"

    # Upload custom thumbnail for medium/deep_dive (and best-effort for shorts)
    if thumbnail_path and thumbnail_path.exists() and video_type != "short":
        try:
            yt.thumbnails().set(
                videoId=vid_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg"),
            ).execute()
        except Exception as exc:
            print(f"[youtube] Thumbnail upload warning ({lang}): {exc}")

    # Strictly respect ENABLE_YOUTUBE_AUTO_COMMENT = False
    if ENABLE_YOUTUBE_AUTO_COMMENT:
        print(f"[youtube] Auto-comment enabled (skipped by policy).")

    return {"video_id": vid_id, "url": yt_url}


def _raise_for_fb(resp: requests.Response, step: str) -> None:
    if not resp.ok:
        code = None
        sub = None
        msg = resp.text[:220]
        try:
            err = resp.json().get("error", {})
            code = err.get("code")
            sub = err.get("error_subcode")
            msg = str(err.get("message", msg))[:220]
        except Exception:
            pass
        raise RuntimeError(f"FB {step} HTTP {resp.status_code} (code={code}, sub={sub}): {msg}")


def _fb_post_with_fallback(path: str, data: Dict[str, Any], host: str = "graph.facebook.com", files=None, timeout: int = 60) -> requests.Response:
    """POST to Facebook Graph API with safe version fallback (v21.0 -> v20.0)."""
    last_resp: Optional[requests.Response] = None
    for ver in (FB_GRAPH_VERSION, "v20.0"):
        url = f"https://{host}/{ver}/{path.lstrip('/')}"
        resp = requests.post(url, data=data, files=files, timeout=timeout)
        last_resp = resp
        if resp.ok:
            return resp
        # Only fall back on non-auth/non-token version issues
        try:
            code = resp.json().get("error", {}).get("code")
            if code in (190, 200):
                break
        except Exception:
            pass
    assert last_resp is not None
    return last_resp


def upload_to_facebook(
    lang: str,
    video_path: Path,
    caption: str,
    title: str,
    publish_at_utc: datetime,
    thumbnail_path: Optional[Path] = None,
    video_type: str = "short",
) -> Dict[str, Any]:
    page_id, page_token = get_fb_credentials(lang)
    if not page_id or not page_token:
        raise RuntimeError(f"Missing Facebook credentials for '{lang}'")

    base_url = f"https://graph.facebook.com/{FB_GRAPH_VERSION}/{page_id}"
    sched_ts = int(publish_at_utc.astimezone(timezone.utc).timestamp())

    if video_type == "short":
        # Facebook Reels 3-step upload (v21.0)
        start_r = requests.post(
            f"{base_url}/video_reels",
            data={"upload_phase": "start", "access_token": page_token},
            timeout=60,
        )
        _raise_for_fb(start_r, "reels start")
        start_data = start_r.json()
        video_id = start_data["video_id"]
        upload_url = start_data["upload_url"]

        file_size = video_path.stat().st_size
        with open(video_path, "rb") as vf:
            up_r = requests.post(
                upload_url,
                headers={
                    "Authorization": f"OAuth {page_token}",
                    "offset": "0",
                    "file_size": str(file_size),
                },
                data=vf,
                timeout=300,
            )
        _raise_for_fb(up_r, "reels transfer")

        fin_r = requests.post(
            f"{base_url}/video_reels",
            data={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "SCHEDULED",
                "scheduled_publish_time": str(sched_ts),
                "description": caption,
                "access_token": page_token,
            },
            timeout=60,
        )
        _raise_for_fb(fin_r, "reels finish")
        return {"video_id": video_id, "url": f"https://www.facebook.com/reel/{video_id}"}

    # Long video (medium / deep_dive) via resumable /videos endpoint
    file_size = video_path.stat().st_size
    init_r = requests.post(
        f"https://graph-video.facebook.com/{FB_GRAPH_VERSION}/{page_id}/videos",
        data={
            "upload_phase": "start",
            "file_size": str(file_size),
            "access_token": page_token,
        },
        timeout=60,
    )
    _raise_for_fb(init_r, "videos start")
    init_data = init_r.json()
    session_id = init_data["upload_session_id"]
    video_id = init_data["video_id"]
    start_off = int(init_data.get("start_offset", 0))
    end_off = int(init_data.get("end_offset", file_size))

    with open(video_path, "rb") as vf:
        while start_off < file_size:
            vf.seek(start_off)
            chunk = vf.read(end_off - start_off)
            tr_r = requests.post(
                f"https://graph-video.facebook.com/{FB_GRAPH_VERSION}/{page_id}/videos",
                data={
                    "upload_phase": "transfer",
                    "upload_session_id": session_id,
                    "start_offset": str(start_off),
                    "access_token": page_token,
                },
                files={"video_file_chunk": ("chunk.mp4", chunk, "video/mp4")},
                timeout=300,
            )
            _raise_for_fb(tr_r, "videos transfer")
            tr_data = tr_r.json()
            start_off = int(tr_data.get("start_offset", file_size))
            end_off = int(tr_data.get("end_offset", file_size))

    fin_r = requests.post(
        f"https://graph-video.facebook.com/{FB_GRAPH_VERSION}/{page_id}/videos",
        data={
            "upload_phase": "finish",
            "upload_session_id": session_id,
            "title": title[:100],
            "description": caption,
            "published": "false",
            "scheduled_publish_time": str(sched_ts),
            "access_token": page_token,
        },
        timeout=60,
    )
    _raise_for_fb(fin_r, "videos finish")

    # Upload custom thumbnail
    if thumbnail_path and thumbnail_path.exists():
        try:
            with open(thumbnail_path, "rb") as tf:
                requests.post(
                    f"https://graph.facebook.com/{FB_GRAPH_VERSION}/{video_id}/thumbnails",
                    data={"is_preferred": "true", "access_token": page_token},
                    files={"source": ("thumb.jpg", tf, "image/jpeg")},
                    timeout=60,
                )
        except Exception as exc:
            print(f"[facebook] Thumbnail upload warning ({lang}): {exc}")

    return {"video_id": video_id, "url": f"https://www.facebook.com/{page_id}/videos/{video_id}"}


def post_facebook_first_comment(lang: str, video_id: str, comment_text: str) -> Optional[str]:
    """Post first comment after stripping accidental URLs and checking API for duplicates."""
    page_id, page_token = get_fb_credentials(lang)
    if not page_id or not page_token:
        return None
    clean_text = re.sub(r"https?://\S+", "", comment_text or "").strip()
    if not clean_text:
        return None

    # Duplicate check via Graph API
    try:
        chk = requests.get(
            f"https://graph.facebook.com/{FB_GRAPH_VERSION}/{video_id}/comments",
            params={"fields": "id,from,message", "limit": 10, "access_token": page_token},
            timeout=30,
        )
        if chk.ok:
            for c in chk.json().get("data", []):
                if str(c.get("from", {}).get("id", "")) == str(page_id):
                    return str(c.get("id"))
    except Exception:
        pass

    r = requests.post(
        f"https://graph.facebook.com/{FB_GRAPH_VERSION}/{video_id}/comments",
        data={"message": clean_text, "access_token": page_token},
        timeout=30,
    )
    if not r.ok:
        raise RuntimeError(f"FB comment failed ({r.status_code}): {r.text[:240]}")
    return str(r.json().get("id", ""))


def send_telegram_message(html_text: str) -> bool:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": html_text[:4000],
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            },
            timeout=25,
        )
        return r.ok
    except Exception as exc:
        print(f"[telegram] Send error: {exc}")
        return False


def send_telegram_error(context: str, error: Exception | str) -> bool:
    msg = (
        f"<b>Terra Archive — Error Alert</b>\n"
        f"Context: <code>{html.escape(str(context)[:200])}</code>\n"
        f"Error: <code>{html.escape(str(error)[:800])}</code>"
    )
    return send_telegram_message(msg)


TELEGRAM_DISPLAY_ORDER = ["en", "es", "de", "fr", "pt", "ja", "ko"]


def _format_batch_label(batch_slot: str, video_type: str, avg_duration_sec: float) -> str:
    if batch_slot == "short_1":
        return f"Short #1 ({avg_duration_sec:.1f}s)" if avg_duration_sec > 0 else "Short #1"
    if batch_slot == "short_2":
        return f"Short #2 ({avg_duration_sec:.1f}s)" if avg_duration_sec > 0 else "Short #2"
    if video_type == "deep_dive" or batch_slot == "deep_dive":
        mins = avg_duration_sec / 60.0 if avg_duration_sec > 0 else 0.0
        return f"Deep Dive 30-40m ({mins:.1f}m)" if mins > 0 else "Deep Dive 30-40m"
    if video_type == "medium" or batch_slot == "medium":
        mins = avg_duration_sec / 60.0 if avg_duration_sec > 0 else 0.0
        return f"Long 8-12m ({mins:.1f}m)" if mins > 0 else "Long 8-12m"
    return f"{batch_slot} ({avg_duration_sec:.1f}s)" if avg_duration_sec > 0 else batch_slot


def send_batch_summary_report(
    batch_slot: str,
    video_type: str,
    topic_title: str,
    results: List[Dict[str, Any]],
) -> bool:
    ok_count = sum(1 for r in results if r.get("yt_ok") and r.get("fb_ok"))
    durs = [float(r["duration_sec"]) for r in results if r.get("duration_sec")]
    avg_dur = (sum(durs) / len(durs)) if durs else 0.0
    batch_label = _format_batch_label(batch_slot, video_type, avg_dur)

    header = f"<b>Terra Archive — {html.escape(batch_label)} • {ok_count}/{len(results)} OK</b>"
    lines = [
        header,
        f"📌 {html.escape(topic_title.strip()[:120])}",
        "",
    ]

    order_map = {code: idx for idx, code in enumerate(TELEGRAM_DISPLAY_ORDER)}
    ordered = sorted(results, key=lambda x: order_map.get(str(x.get("lang", "")).lower(), 99))

    for r in ordered:
        lang = str(r.get("lang", "")).upper()
        pub_str = format_dhaka_time(r["publish_at"]) if r.get("publish_at") else "—"
        yt_part = (
            f'<a href="{html.escape(r["yt_url"])}">YT</a>'
            if r.get("yt_ok") and r.get("yt_url")
            else "YT ❌"
        )
        fb_part = (
            f'<a href="{html.escape(r["fb_url"])}">FB</a>'
            if r.get("fb_ok") and r.get("fb_url")
            else "FB ❌"
        )
        lines.append(f"🌐 {lang} — {pub_str} | {yt_part} • {fb_part}")
    return send_telegram_message("\n".join(lines))
