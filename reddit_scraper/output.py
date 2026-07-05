"""Write scrape results to JSON (full data) and optionally CSV (flat posts)."""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings

CSV_COLUMNS = [
    "id", "title", "author", "score", "upvote_ratio", "num_comments",
    "created", "flair", "url", "permalink", "selftext",
]


def _iso(created_utc: float) -> str:
    return datetime.fromtimestamp(created_utc, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _convert_timestamps(comments: list[dict]) -> list[dict]:
    for c in comments:
        c["created"] = _iso(c.pop("created_utc", 0))
        _convert_timestamps(c["replies"])
    return comments


def write_results(posts: list[dict], settings: Settings, total_seen: int) -> tuple[Path, Path | None]:
    out_dir = Path(settings.output_directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = out_dir / f"{settings.subreddit}_{timestamp}"

    for post in posts:
        post["created"] = _iso(post.pop("created_utc", 0))
        if "comments" in post:
            _convert_timestamps(post["comments"])

    result = {
        "metadata": {
            "subreddit": settings.subreddit,
            "sort": settings.sort,
            "time_range": settings.time_range if settings.sort == "top" else None,
            "scraped_at": datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "posts_requested": settings.post_limit,
            "posts_saved": len(posts),
            "posts_scanned": total_seen,
            "filters": {
                "min_upvotes": settings.min_upvotes,
                "max_upvotes": settings.max_upvotes,
                "after_date": settings.after_date.strftime("%Y-%m-%d") if settings.after_date else None,
                "before_date": settings.before_date.strftime("%Y-%m-%d") if settings.before_date else None,
                "comments_enabled": settings.comments_enabled,
                "comment_min_upvotes": settings.comment_min_upvotes,
                "comment_max_per_post": settings.comment_max_per_post,
            },
        },
        "posts": posts,
    }

    json_path = base.with_suffix(".json")
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    csv_path = None
    if settings.csv:
        csv_path = base.with_suffix(".csv")
        # utf-8-sig so Excel on Windows detects the encoding
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(posts)

    return json_path, csv_path
