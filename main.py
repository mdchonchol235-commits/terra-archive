"""CLI entry point for Terra Archive automated video factory."""
from __future__ import annotations

import argparse
import sys

from engine.pipeline import run_batch


def main() -> int:
    parser = argparse.ArgumentParser(description="Terra Archive — 14-Platform Video Factory")
    parser.add_argument(
        "--type",
        dest="video_type",
        choices=["short", "medium", "deep_dive"],
        default="short",
    )
    parser.add_argument("--slot", dest="batch_slot", default="short_1")
    parser.add_argument("--languages", default="", help="Comma-separated languages (default: all 7)")
    parser.add_argument("--topic", default="", help="Optional forced topic title")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    langs = [x.strip() for x in args.languages.split(",") if x.strip()] or None
    forced = args.topic.strip() or None

    res = run_batch(
        video_type=args.video_type,
        batch_slot=args.batch_slot,
        languages=langs,
        forced_topic=forced,
        dry_run=args.dry_run,
    )
    print(f"[main] Completed: {res['status']} ({res['ok']}/{res['total']})")
    return 0 if res["ok"] > 0 or args.dry_run else 1


if __name__ == "__main__":
    sys.exit(main())
