"""End-to-end 7-language Terra Archive pipeline orchestrator."""
from __future__ import annotations

import shutil
import traceback
from typing import Any, Dict, List, Optional

from engine.audio_mixer import mix_audio_with_sfx
from engine.config import (
    LANGUAGE_ORDER,
    OUTPUT_DIR,
    TEMP_DIR,
    VIDEO_SPECS,
    compute_next_publish_time,
)
from engine.db import find_existing_upload, insert_video, record_pipeline_run
from engine.media_fetcher import fetch_scene_image
from engine.publisher import (
    send_batch_summary_report,
    send_telegram_error,
    upload_to_facebook,
    upload_to_youtube,
)
from engine.script_generator import (
    choose_topic,
    generate_master_script,
    localize_script,
    mark_topic_used,
)
from engine.thumbnail_generator import generate_thumbnail
from engine.video_composer import compose_video
from engine.voice_synthesizer import build_gold_karaoke_ass, synthesize_scene_voices


def run_batch(
    video_type: str = "short",
    batch_slot: str = "short_1",
    languages: Optional[List[str]] = None,
    forced_topic: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    if video_type not in VIDEO_SPECS:
        raise ValueError(f"Unsupported video_type: {video_type}")

    spec = VIDEO_SPECS[video_type]
    width, height, fps = spec["width"], spec["height"], spec["fps"]
    target_langs = languages or list(LANGUAGE_ORDER)

    print(f"[pipeline] Starting batch={batch_slot} type={video_type} langs={target_langs} dry_run={dry_run}")
    topic = choose_topic(video_type=video_type, forced_topic=forced_topic)
    print(f"[pipeline] Selected topic: {topic['topic_title']} (realm={topic['realm']})")

    master = generate_master_script(topic, video_type=video_type)
    print(f"[pipeline] Master script generated: {master['word_count']} words, {len(master['scenes'])} scenes")

    # Pre-generate shared scene images ONCE per batch (saves Cloudflare AI calls & keeps visual cohesion)
    shared_dir = TEMP_DIR / f"{batch_slot}_{topic['topic_key']}"
    shared_img_dir = shared_dir / "scenes"
    shared_img_dir.mkdir(parents=True, exist_ok=True)
    scene_images = []
    for idx, sc in enumerate(master["scenes"]):
        img_p = shared_img_dir / f"scene_{idx:03d}.jpg"
        fetch_scene_image(
            prompt=sc.get("visual_prompt", topic["topic_title"]),
            out_path=img_p,
            width=width,
            height=height,
            fallback_query=f"{topic['realm']} nature documentary",
        )
        scene_images.append(img_p)

    results: List[Dict[str, Any]] = []
    for lang in target_langs:
        lang_work = shared_dir / lang
        lang_out = OUTPUT_DIR / f"{batch_slot}_{lang}_{topic['topic_key']}"
        lang_out.mkdir(parents=True, exist_ok=True)
        publish_at = compute_next_publish_time(lang, batch_slot)

        row_result: Dict[str, Any] = {
            "lang": lang,
            "publish_at": publish_at,
            "duration_sec": 0.0,
            "yt_ok": False,
            "fb_ok": False,
            "yt_url": "",
            "fb_url": "",
        }
        try:
            loc = localize_script(master, lang)
            voice_mp3, scene_durs, words = synthesize_scene_voices(
                loc["scenes"], lang=lang, work_dir=lang_work, video_type=video_type
            )
            row_result["duration_sec"] = round(sum(scene_durs), 2)
            ass_path = lang_work / f"subs_{lang}.ass"
            build_gold_karaoke_ass(words, ass_path, width=width, height=height, lang=lang)

            mixed_wav = lang_work / f"audio_{lang}.wav"
            mix_audio_with_sfx(voice_mp3, scene_durs, loc.get("sfx_mood", "ocean"), mixed_wav)

            thumb_path = lang_out / "thumbnail.jpg"
            _, thumb_hash = generate_thumbnail(
                prompt=loc.get("thumbnail_prompt", topic["topic_title"]),
                headline=loc.get("thumbnail_headline", topic["topic_title"]),
                out_path=thumb_path,
                lang=lang,
                realm=topic["realm"],
            )

            video_mp4 = lang_out / f"{lang}_{video_type}.mp4"
            compose_video(
                image_paths=scene_images[: len(scene_durs)],
                scene_durations=scene_durs,
                mixed_audio=mixed_wav,
                ass_path=ass_path,
                out_mp4=video_mp4,
                width=width,
                height=height,
                fps=fps,
                video_type=video_type,
                hook_banner=loc.get("hook_banner", ""),
                era_badge=loc.get("era_badge", ""),
                lang=lang,
            )

            yt_id = None
            yt_url = None
            fb_id = None
            fb_url = None

            if not dry_run:
                existing = find_existing_upload(topic["topic_key"], lang, batch_slot, hours_back=24)
                if existing and existing.get("youtube_video_id"):
                    yt_id = existing["youtube_video_id"]
                    yt_url = existing.get("youtube_url") or ""
                    row_result["yt_ok"] = True
                    row_result["yt_url"] = yt_url
                    print(f"[pipeline] Skipping duplicate YT upload ({lang} / {batch_slot}): {yt_id}")
                else:
                    try:
                        yt_res = upload_to_youtube(
                            lang=lang,
                            video_path=video_mp4,
                            title=loc["title"],
                            description=loc["description"],
                            tags=loc["tags"],
                            publish_at_utc=publish_at,
                            thumbnail_path=thumb_path,
                            video_type=video_type,
                        )
                        yt_id = yt_res["video_id"]
                        yt_url = yt_res["url"]
                        row_result["yt_ok"] = True
                        row_result["yt_url"] = yt_url
                    except Exception as exc:
                        print(f"[pipeline] YT upload error ({lang}): {exc}")
                        send_telegram_error(f"YouTube upload ({lang} / {batch_slot})", exc)

                if existing and existing.get("facebook_video_id"):
                    fb_id = existing["facebook_video_id"]
                    fb_url = existing.get("facebook_url") or ""
                    row_result["fb_ok"] = True
                    row_result["fb_url"] = fb_url
                    print(f"[pipeline] Skipping duplicate FB upload ({lang} / {batch_slot}): {fb_id}")
                else:
                    try:
                        fb_res = upload_to_facebook(
                            lang=lang,
                            video_path=video_mp4,
                            caption=loc["fb_caption"],
                            title=loc["title"],
                            publish_at_utc=publish_at,
                            thumbnail_path=thumb_path,
                            video_type=video_type,
                        )
                        fb_id = fb_res["video_id"]
                        fb_url = fb_res["url"]
                        row_result["fb_ok"] = True
                        row_result["fb_url"] = fb_url
                    except Exception as exc:
                        print(f"[pipeline] FB upload error ({lang}): {exc}")
                        send_telegram_error(f"Facebook upload ({lang} / {batch_slot})", exc)
                if existing and (existing.get("youtube_video_id") or existing.get("facebook_video_id")):
                    results.append(row_result)
                    continue
            else:
                row_result["yt_ok"] = True
                row_result["fb_ok"] = True

            insert_video(
                {
                    "topic_key": topic["topic_key"],
                    "topic_title": topic["topic_title"],
                    "realm": topic["realm"],
                    "video_type": video_type,
                    "language": lang,
                    "title": loc["title"],
                    "description": loc["description"],
                    "tags": loc["tags"],
                    "hashtags": loc["hashtags"],
                    "script_text": loc["full_narration"],
                    "word_count": loc["word_count"],
                    "duration_sec": round(sum(scene_durs), 2),
                    "batch_slot": batch_slot,
                    "status": "scheduled" if (row_result["yt_ok"] or row_result["fb_ok"]) else "error",
                    "youtube_video_id": yt_id,
                    "youtube_url": yt_url,
                    "youtube_publish_at": publish_at.isoformat() if yt_id else None,
                    "facebook_video_id": fb_id,
                    "facebook_url": fb_url,
                    "facebook_publish_at": publish_at.isoformat() if fb_id else None,
                    "thumbnail_hash": thumb_hash,
                    "thumbnail_prompt": loc.get("thumbnail_prompt", "")[:300],
                    "pending_comment_text": loc.get("first_comment", ""),
                }
            )
        except Exception as exc:
            traceback.print_exc()
            send_telegram_error(f"Pipeline lang={lang} slot={batch_slot}", exc)
        finally:
            # Aggressive cleanup per language to protect runner disk space
            shutil.rmtree(lang_work, ignore_errors=True)
            shutil.rmtree(lang_out, ignore_errors=True)

        results.append(row_result)
        import time as _time
        _time.sleep(1.2)  # small inter-language delay to prevent Gemini 429 bursts

    shutil.rmtree(shared_dir, ignore_errors=True)
    mark_topic_used(topic, video_type)

    ok_langs = sum(1 for r in results if r.get("yt_ok") and r.get("fb_ok"))
    status = "success" if ok_langs == len(results) else ("partial" if ok_langs > 0 else "failed")
    record_pipeline_run(
        batch_slot=batch_slot,
        video_type=video_type,
        status=status,
        languages_ok=ok_langs,
        languages_total=len(results),
        summary_text=f"{topic['topic_title']} ({ok_langs}/{len(results)})",
    )

    if not dry_run:
        send_batch_summary_report(batch_slot, video_type, topic["topic_title"], results)

    return {"topic": topic, "status": status, "ok": ok_langs, "total": len(results), "results": results}
