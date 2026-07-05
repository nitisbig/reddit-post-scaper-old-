"""Command-line interface: parse args, run the scrape, print a summary."""

import argparse
import sys

from . import config
from .config import ConfigError, Settings
from .fetcher import FetchError, RequestsTransport, fetch_comments, fetch_posts
from .filters import cap_comments, count_comments
from .output import write_results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scraper.py",
        description="Scrape posts and comments from a subreddit using Reddit's public JSON API.",
        epilog="Values not given on the command line come from settings.json.",
    )
    parser.add_argument("-s", "--subreddit", help="subreddit name (without r/)")
    parser.add_argument("--sort", choices=config.VALID_SORTS, help="listing to fetch from")
    parser.add_argument("--time", dest="time_range", choices=config.VALID_TIME_RANGES,
                        help="time range for --sort top")
    parser.add_argument("--limit", dest="post_limit", type=int,
                        help="number of matching posts to collect")
    parser.add_argument("--min-upvotes", type=int, help="keep posts with at least this score")
    parser.add_argument("--max-upvotes", type=int, help="keep posts with at most this score")
    parser.add_argument("--after", dest="after_date", metavar="YYYY-MM-DD",
                        help="keep posts created on or after this date")
    parser.add_argument("--before", dest="before_date", metavar="YYYY-MM-DD",
                        help="keep posts created on or before this date")
    parser.add_argument("--no-comments", action="store_true", help="skip fetching comments")
    parser.add_argument("--comment-min-upvotes", type=int,
                        help="keep comments with at least this score")
    parser.add_argument("--comment-limit", dest="comment_max_per_post", type=int,
                        help="max comments kept per post")
    parser.add_argument("--csv", action="store_true", default=None,
                        help="also write a flat posts CSV")
    parser.add_argument("-o", "--output-dir", dest="output_directory", help="output directory")
    parser.add_argument("--transport", choices=config.VALID_TRANSPORTS,
                        help="auto (default): plain HTTP, falling back to a Playwright "
                             "browser if Reddit blocks the connection")
    parser.add_argument("--settings", default="settings.json", help="path to settings file")
    return parser


def _make_browser_transport():
    from .browser import BrowserTransport
    return BrowserTransport()


def _scrape(transport, settings: Settings) -> tuple[list[dict], int, int]:
    posts, total_seen = fetch_posts(transport, settings)

    total_comments = 0
    if settings.comments_enabled and posts:
        print(f"Fetching comments for {len(posts)} posts...")
        for i, post in enumerate(posts, 1):
            comments = fetch_comments(transport, post["id"], settings)
            comments = cap_comments(comments, settings.comment_max_per_post)
            post["comments"] = comments
            total_comments += count_comments(comments)
            print(f"  [{i}/{len(posts)}] {str(post['title'])[:60]!r}: "
                  f"{count_comments(comments)} comments kept")
    return posts, total_seen, total_comments


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    overrides = {k: v for k, v in vars(args).items() if k != "settings"}
    if args.no_comments:
        overrides["comments_enabled"] = False
    overrides.pop("no_comments", None)

    try:
        settings = config.load(args.settings, overrides)
    except ConfigError as e:
        print(f"Settings error: {e}", file=sys.stderr)
        return 1

    print(f"Scraping r/{settings.subreddit} ({settings.sort}"
          + (f", {settings.time_range}" if settings.sort == "top" else "")
          + f") — goal: {settings.post_limit} posts, "
          + f"upvotes {settings.min_upvotes if settings.min_upvotes is not None else 'any'}"
          + (f"–{settings.max_upvotes}" if settings.max_upvotes is not None else "+"))

    try:
        if settings.transport == "browser":
            print("Starting browser transport (Playwright)...")
            transport = _make_browser_transport()
        else:
            transport = RequestsTransport()
    except RuntimeError as e:
        print(f"Transport error: {e}", file=sys.stderr)
        return 1

    try:
        try:
            posts, total_seen, total_comments = _scrape(transport, settings)
        except FetchError as e:
            if not (e.blocked and settings.transport == "auto"):
                raise
            print(f"\nPlain HTTP is blocked by Reddit ({e}).")
            print("Falling back to browser transport (Playwright)...")
            transport.close()
            transport = _make_browser_transport()
            posts, total_seen, total_comments = _scrape(transport, settings)
    except FetchError as e:
        print(f"Fetch error: r/{settings.subreddit} — {e}", file=sys.stderr)
        return 1
    except RuntimeError as e:
        print(f"Transport error: {e}", file=sys.stderr)
        return 1
    finally:
        transport.close()

    json_path, csv_path = write_results(posts, settings, total_seen)

    print(f"\nDone. {len(posts)} posts saved ({total_seen} scanned"
          + (f", {total_comments} comments kept" if settings.comments_enabled else "")
          + ")")
    print(f"  JSON: {json_path.resolve()}")
    if csv_path:
        print(f"  CSV:  {csv_path.resolve()}")
    if not posts:
        print("  Warning: no posts matched your filters — try lowering --min-upvotes "
              "or widening the date range.")
    return 0
