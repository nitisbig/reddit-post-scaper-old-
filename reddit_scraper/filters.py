"""Post and comment filtering logic."""

from datetime import datetime, timezone

from .config import Settings


def post_passes_filters(post: dict, settings: Settings) -> bool:
    score = post.get("score", 0)
    if settings.min_upvotes is not None and score < settings.min_upvotes:
        return False
    if settings.max_upvotes is not None and score > settings.max_upvotes:
        return False

    created = datetime.fromtimestamp(post.get("created_utc", 0), tz=timezone.utc)
    if settings.after_date and created < settings.after_date:
        return False
    if settings.before_date and created > settings.before_date:
        return False
    return True


def count_comments(comments: list[dict]) -> int:
    return sum(1 + count_comments(c["replies"]) for c in comments)


def cap_comments(comments: list[dict], max_total: int) -> list[dict]:
    """Keep only the top max_total comments by score across the whole tree.

    Scores are collected tree-wide, a cutoff is derived, and the tree is pruned
    so structure is preserved. A pruned parent removes its subtree (a reply
    without its parent has no context).
    """
    if max_total <= 0:
        return []
    scores: list[int] = []

    def collect(nodes):
        for node in nodes:
            scores.append(node["score"])
            collect(node["replies"])

    collect(comments)
    if len(scores) <= max_total:
        return comments

    cutoff = sorted(scores, reverse=True)[max_total - 1]
    kept = 0

    def prune(nodes):
        nonlocal kept
        result = []
        for node in nodes:
            if kept >= max_total or node["score"] < cutoff:
                continue
            kept += 1
            node["replies"] = prune(node["replies"])
            result.append(node)
        return result

    return prune(comments)
