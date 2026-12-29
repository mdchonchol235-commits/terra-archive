"""Dual-backend database layer: Supabase (primary) + local_db.json (fallback/sync)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from engine.config import (
    LOCAL_DB_PATH,
    RECENT_THUMBNAILS_PATH,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
)

_supabase_client = None


def _get_supabase():
    global _supabase_client
    if _supabase_client is not None:
        return _supabase_client
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        return None
    try:
        from supabase import create_client
        _supabase_client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
        return _supabase_client
    except Exception as exc:
        print(f"[db] Supabase init warning: {exc}")
        return None


def _read_local_db() -> Dict[str, Any]:
    if not LOCAL_DB_PATH.exists():
        return {"videos": [], "topic_history": [], "pipeline_runs": []}
    try:
        with open(LOCAL_DB_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            data.setdefault("videos", [])
            data.setdefault("topic_history", [])
            data.setdefault("pipeline_runs", [])
            return data
    except Exception:
        return {"videos": [], "topic_history": [], "pipeline_runs": []}


def _write_local_db(data: Dict[str, Any]) -> None:
    LOCAL_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Trim videos/runs to keep git repo compact (keep last 400 videos)
    data["videos"] = data.get("videos", [])[-400:]
    data["topic_history"] = data.get("topic_history", [])[-500:]
    data["pipeline_runs"] = data.get("pipeline_runs", [])[-200:]
    with open(LOCAL_DB_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_recent_topic_keys(days: int = 30) -> List[str]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    keys: List[str] = []
    sb = _get_supabase()
    if sb:
        try:
            res = (
                sb.table("topic_history")
                .select("topic_key")
                .gte("used_at", cutoff)
                .order("used_at", desc=True)
                .limit(200)
                .execute()
            )
            keys.extend([r["topic_key"] for r in (res.data or []) if r.get("topic_key")])
        except Exception as exc:
            print(f"[db] Supabase get_recent_topic_keys error: {exc}")
    local = _read_local_db()
    for row in reversed(local.get("topic_history", [])):
        tk = row.get("topic_key")
        if tk and tk not in keys:
            keys.append(tk)
    return keys


def record_topic(topic_key: str, topic_title: str, realm: str, video_type: str) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    sb = _get_supabase()
    if sb:
        try:
            sb.table("topic_history").upsert(
                {
                    "topic_key": topic_key,
                    "topic_title": topic_title,
                    "realm": realm,
                    "video_type": video_type,
                    "used_at": now_iso,
                },
                on_conflict="topic_key",
            ).execute()
        except Exception as exc:
            print(f"[db] Supabase record_topic error: {exc}")
    local = _read_local_db()
    local["topic_history"] = [r for r in local["topic_history"] if r.get("topic_key") != topic_key]
    local["topic_history"].append(
        {
            "topic_key": topic_key,
            "topic_title": topic_title,
            "realm": realm,
            "video_type": video_type,
            "used_at": now_iso,
        }
    )
    _write_local_db(local)


def insert_video(record: Dict[str, Any]) -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    rec = dict(record)
    rec.setdefault("id", str(uuid.uuid4()))
    rec.setdefault("created_at", now_iso)
    rec.setdefault("updated_at", now_iso)

    sb = _get_supabase()
    if sb:
        try:
            res = sb.table("videos").insert(rec).execute()
            if res.data:
                rec = res.data[0]
        except Exception as exc:
            print(f"[db] Supabase insert_video error: {exc}")

    local = _read_local_db()
    local["videos"].append(rec)
    _write_local_db(local)
    return rec


def update_video(video_id: str, updates: Dict[str, Any]) -> None:
    updates = dict(updates)
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    sb = _get_supabase()
    if sb:
        try:
            sb.table("videos").update(updates).eq("id", video_id).execute()
        except Exception as exc:
            print(f"[db] Supabase update_video error: {exc}")
    local = _read_local_db()
    for row in local["videos"]:
        if row.get("id") == video_id:
            row.update(updates)
            break
    _write_local_db(local)


def get_uncommented_fb_videos(hours_back: int = 48) -> List[Dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours_back)).isoformat()
    rows: List[Dict[str, Any]] = []
    sb = _get_supabase()
    if sb:
        try:
            res = (
                sb.table("videos")
                .select("*")
                .not_.is_("facebook_video_id", "null")
                .is_("facebook_commented_at", "null")
                .gte("created_at", cutoff)
                .order("created_at", desc=False)
                .limit(50)
                .execute()
            )
            rows = res.data or []
            if rows:
                return rows
        except Exception as exc:
            print(f"[db] Supabase get_uncommented_fb_videos error: {exc}")
    local = _read_local_db()
    for row in local.get("videos", []):
        if (
            row.get("facebook_video_id")
            and not row.get("facebook_commented_at")
            and row.get("created_at", "") >= cutoff
        ):
            rows.append(row)
    return rows


def find_existing_upload(
    topic_key: str,
    language: str,
    batch_slot: str,
    hours_back: int = 24,
) -> Optional[Dict[str, Any]]:
    """Return an existing scheduled/uploaded video for (topic_key, language, batch_slot) to prevent duplicates."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours_back)).isoformat()
    sb = _get_supabase()
    if sb:
        try:
            res = (
                sb.table("videos")
                .select("id,youtube_video_id,youtube_url,facebook_video_id,facebook_url,status")
                .eq("topic_key", topic_key)
                .eq("language", language)
                .eq("batch_slot", batch_slot)
                .gte("created_at", cutoff)
                .limit(1)
                .execute()
            )
            if res.data:
                return res.data[0]
        except Exception as exc:
            print(f"[db] Supabase find_existing_upload warning: {exc}")
    local = _read_local_db()
    for row in reversed(local.get("videos", [])):
        if (
            row.get("topic_key") == topic_key
            and row.get("language") == language
            and row.get("batch_slot") == batch_slot
            and row.get("created_at", "") >= cutoff
            and (row.get("youtube_video_id") or row.get("facebook_video_id"))
        ):
            return row
    return None


def cleanup_old_local_comment_records(hours: int = 72) -> int:
    """Prune stale temporary comment markers older than 72 hours."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    local = _read_local_db()
    removed = 0
    for row in local.get("videos", []):
        if row.get("created_at", "") < cutoff and "pending_comment_text" in row:
            row.pop("pending_comment_text", None)
            removed += 1
    if removed:
        _write_local_db(local)
    return removed


def record_pipeline_run(
    batch_slot: str,
    video_type: str,
    status: str,
    languages_ok: int,
    languages_total: int,
    summary_text: str,
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    row = {
        "id": str(uuid.uuid4()),
        "batch_slot": batch_slot,
        "video_type": video_type,
        "status": status,
        "languages_ok": languages_ok,
        "languages_total": languages_total,
        "summary_text": summary_text[:2000],
        "started_at": now_iso,
        "finished_at": now_iso,
    }
    sb = _get_supabase()
    if sb:
        try:
            sb.table("pipeline_runs").insert(row).execute()
        except Exception as exc:
            print(f"[db] Supabase record_pipeline_run error: {exc}")
    local = _read_local_db()
    local["pipeline_runs"].append(row)
    _write_local_db(local)


def load_recent_thumbnails(days: int = 10, max_items: int = 10) -> List[Dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    entries: List[Dict[str, Any]] = []
    if RECENT_THUMBNAILS_PATH.exists():
        try:
            with open(RECENT_THUMBNAILS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                raw = data.get("entries", []) if isinstance(data, dict) else []
                entries = [e for e in raw if e.get("created_at", "") >= cutoff]
        except Exception:
            entries = []
    return entries[-max_items:]


def save_recent_thumbnail(bg_hash: str, prompt: str, headline: str, lang: str = "en") -> None:
    entries = load_recent_thumbnails(days=10, max_items=30)
    entries.append(
        {
            "bg_hash": bg_hash,
            "prompt": prompt[:300],
            "headline": headline[:80],
            "language": lang,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    entries = entries[-30:]
    RECENT_THUMBNAILS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RECENT_THUMBNAILS_PATH, "w", encoding="utf-8") as f:
        json.dump({"entries": entries}, f, ensure_ascii=False, indent=2)
    sb = _get_supabase()
    if sb:
        try:
            sb.table("thumbnail_history").insert(
                {
                    "bg_hash": bg_hash,
                    "prompt": prompt[:300],
                    "headline": headline[:80],
                    "language": lang,
                }
            ).execute()
        except Exception:
            pass
