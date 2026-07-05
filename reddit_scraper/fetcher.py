"""Fetch subreddit listings and post comments from Reddit's public JSON endpoints.

Two interchangeable transports:
- RequestsTransport: direct HTTP via the requests library (fast; some networks
  are blocked by Reddit's security layer and get 403s).
- BrowserTransport (browser.py): Playwright fallback for blocked networks.
"""

import json
import time

import requests

from .config import Settings
from .filters import post_passes_filters

USER_AGENT = "windows:reddit-scraper:1.0 (personal use script)"
MAX_RETRIES = 3
PAGE_SIZE = 100
LISTING_HARD_CAP = 1000  # Reddit stops paginating listings around here


class FetchError(Exception):
    def __init__(self, message: str, blocked: bool = False):
        super().__init__(message)
        self.blocked = blocked


class RequestsTransport:
    name = "requests"
    base_url = "https://www.reddit.com"

    def __init__(self):
        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT

    def get(self, path: str, params: dict) -> tuple[int, str]:
        resp = self._session.get(f"{self.base_url}{path}", params=params, timeout=30)
        return resp.status_code, resp.text

    def close(self):
        self._session.close()


def _get_json(transport, path: str, params: dict, delay: float):
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            status, body = transport.get(path, params)
        except FetchError:
            raise
        except Exception as e:
            last_error = f"network error: {e}"
        else:
            if status == 200:
                try:
                    return json.loads(body)
                except json.JSONDecodeError:
                    last_error = "response was not valid JSON"
            elif status == 404:
                raise FetchError("not found (404) — check the subreddit name")
            elif status == 403:
                raise FetchError(
                    "access forbidden (403) — Reddit is blocking this connection, "
                    "or the subreddit is private/banned",
                    blocked=True,
                )
            elif status == 429 or status >= 500:
                last_error = f"HTTP {status}"
            else:
                raise FetchError(f"unexpected HTTP {status} for {path}")
        if attempt < MAX_RETRIES:
            backoff = delay + 2 ** attempt  # 2s, 4s on top of base delay
            print(f"  Request failed ({last_error}), retrying in {backoff:.0f}s "
                  f"(attempt {attempt}/{MAX_RETRIES})...")
            time.sleep(backoff)
    raise FetchError(
        f"giving up after {MAX_RETRIES} attempts ({last_error}). "
        "Reddit may be rate-limiting this connection — wait a few minutes and retry."
    )


def _post_from_child(child: dict) -> dict:
    d = child.get("data", {})
    return {
        "id": d.get("id"),
        "title": d.get("title"),
        "author": d.get("author"),
        "score": d.get("score", 0),
        "upvote_ratio": d.get("upvote_ratio"),
        "num_comments": d.get("num_comments", 0),
        "created_utc": d.get("created_utc", 0),
        "url": d.get("url"),
        "permalink": f"https://www.reddit.com{d.get('permalink', '')}",
        "selftext": d.get("selftext", ""),
        "flair": d.get("link_flair_text"),
        "is_video": d.get("is_video", False),
        "over_18": d.get("over_18", False),
    }


def _comment_from_child(child: dict, min_upvotes: int) -> dict | None:
    """Convert one comment subtree, dropping comments (and their subtrees) below min_upvotes."""
    if child.get("kind") != "t1":  # skips "more" stubs
        return None
    d = child.get("data", {})
    if d.get("score", 0) < min_upvotes:
        return None
    replies = []
    replies_listing = d.get("replies")
    if isinstance(replies_listing, dict):
        for reply_child in replies_listing.get("data", {}).get("children", []):
            reply = _comment_from_child(reply_child, min_upvotes)
            if reply:
                replies.append(reply)
    return {
        "id": d.get("id"),
        "author": d.get("author"),
        "score": d.get("score", 0),
        "created_utc": d.get("created_utc", 0),
        "body": d.get("body", ""),
        "replies": replies,
    }


def fetch_posts(transport, settings: Settings) -> tuple[list[dict], int]:
    """Paginate the subreddit listing until post_limit filtered posts are found.

    Returns (matched_posts, total_seen).
    """
    path = f"/r/{settings.subreddit}/{settings.sort}.json"
    matched: list[dict] = []
    seen = 0
    after = None
    page = 0

    while len(matched) < settings.post_limit and seen < LISTING_HARD_CAP:
        page += 1
        params = {"limit": PAGE_SIZE, "raw_json": 1}
        if settings.sort == "top":
            params["t"] = settings.time_range
        if after:
            params["after"] = after

        data = _get_json(transport, path, params, settings.request_delay_seconds)
        children = data.get("data", {}).get("children", [])
        if not children:
            break

        for child in children:
            if child.get("kind") != "t3":
                continue
            seen += 1
            post = _post_from_child(child)
            if post_passes_filters(post, settings):
                matched.append(post)
                if len(matched) >= settings.post_limit:
                    break

        print(f"  Page {page}: {len(matched)}/{settings.post_limit} posts matched "
              f"({seen} seen)")

        after = data.get("data", {}).get("after")
        if not after:
            break
        time.sleep(settings.request_delay_seconds)

    if len(matched) < settings.post_limit:
        print(f"  Warning: only {len(matched)} of the requested {settings.post_limit} posts "
              f"matched the filters (listing exhausted after {seen} posts).")
    return matched, seen


def fetch_comments(transport, post_id: str, settings: Settings) -> list[dict]:
    """Fetch and filter the comment tree for one post."""
    path = f"/comments/{post_id}.json"
    params = {"limit": PAGE_SIZE, "sort": "top", "raw_json": 1}
    data = _get_json(transport, path, params, settings.request_delay_seconds)

    # Response is [post_listing, comment_listing]
    if not isinstance(data, list) or len(data) < 2:
        return []
    comments = []
    for child in data[1].get("data", {}).get("children", []):
        comment = _comment_from_child(child, settings.comment_min_upvotes)
        if comment:
            comments.append(comment)
    return comments
