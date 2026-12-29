"""Facebook auto first-comment worker with 48h catch-up, API dedupe, URL stripping, and 72h cleanup."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from engine.config import ENABLE_FACEBOOK_AUTO_COMMENT
from engine.db import (
    cleanup_old_local_comment_records,
    get_uncommented_fb_videos,
    update_video,
)
from engine.publisher import post_facebook_first_comment


def main() -> int:
    parser = argparse.ArgumentParser(description="Terra Archive Facebook Auto First-Comment")
    parser.add_argument("--languages", default="", help="Optional comma-separated languages")
    parser.add_argument("--hours-back", type=int, default=48)
    args = parser.parse_args()

    if not ENABLE_FACEBOOK_AUTO_COMMENT:
        print("[comment] Facebook auto-comment disabled.")
        return 0

    lang_filter = {x.strip().lower() for x in args.languages.split(",") if x.strip()}
    pending = get_uncommented_fb_videos(hours_back=args.hours_back)
    posted = 0
    for row in pending:
        lang = str(row.get("language", "en")).lower()
        if lang_filter and lang not in lang_filter:
            continue
        vid_id = row.get("facebook_video_id")
        if not vid_id:
            continue
        comment_text = (
            row.get("pending_comment_text")
            or "Which discovery amazed you the most? Share your thoughts below!"
        )
        try:
            cid = post_facebook_first_comment(lang, str(vid_id), comment_text)
            if cid:
                update_video(
                    row["id"],
                    {
                        "facebook_comment_id": cid,
                        "facebook_commented_at": datetime.now(timezone.utc).isoformat(),
                        "pending_comment_text": "",
                    },
                )
                posted += 1
                print(f"[comment] Posted on FB {lang} video={vid_id} comment={cid}")
        except Exception as exc:
            print(f"[comment] Skip/retry {lang} video={vid_id}: {exc}")

    pruned = cleanup_old_local_comment_records(hours=72)
    print(f"[comment] Done. posted={posted}, cleaned_72h={pruned}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
