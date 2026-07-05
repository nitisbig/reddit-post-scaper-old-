"""Load, validate, and merge settings from settings.json and CLI overrides."""

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

VALID_SORTS = ("top", "hot", "new")
VALID_TIME_RANGES = ("hour", "day", "week", "month", "year", "all")
VALID_TRANSPORTS = ("auto", "requests", "browser")

DEFAULT_SETTINGS = {
    "subreddit": "python",
    "sort": "top",
    "time_range": "week",
    "post_limit": 25,
    "post_filters": {
        "min_upvotes": 100,
        "max_upvotes": None,
        "after_date": None,
        "before_date": None,
    },
    "comments": {
        "enabled": True,
        "min_upvotes": 10,
        "max_per_post": 20,
    },
    "output": {
        "directory": "output",
        "csv": False,
    },
    "request_delay_seconds": 1.5,
    "transport": "auto",
}


class ConfigError(Exception):
    pass


@dataclass
class Settings:
    subreddit: str = "python"
    sort: str = "top"
    time_range: str = "week"
    post_limit: int = 25
    min_upvotes: int | None = 100
    max_upvotes: int | None = None
    after_date: datetime | None = None
    before_date: datetime | None = None
    comments_enabled: bool = True
    comment_min_upvotes: int = 10
    comment_max_per_post: int = 20
    output_directory: str = "output"
    csv: bool = False
    request_delay_seconds: float = 1.5
    transport: str = "auto"
    settings_path: Path = field(default_factory=lambda: Path("settings.json"))


def _parse_date(value, key, end_of_day=False):
    if value is None:
        return None
    try:
        dt = datetime.strptime(str(value), "%Y-%m-%d")
    except ValueError:
        raise ConfigError(f'"{key}" must be a YYYY-MM-DD date, got: {value!r}')
    if end_of_day:
        dt = dt.replace(hour=23, minute=59, second=59)
    return dt.replace(tzinfo=timezone.utc)


def _get(data, *keys, default=None):
    for key in keys:
        if not isinstance(data, dict) or key not in data:
            return default
        data = data[key]
    return data


def write_default_settings(path: Path) -> None:
    path.write_text(json.dumps(DEFAULT_SETTINGS, indent=2) + "\n", encoding="utf-8")


def load(settings_path: str = "settings.json", overrides: dict | None = None) -> Settings:
    """Build Settings from defaults <- settings.json <- CLI overrides.

    Creates a default settings.json (and exits) if the file is missing and
    no path override was given, so first-time users get a template to edit.
    """
    path = Path(settings_path)
    if not path.exists():
        write_default_settings(path)
        print(f"Created default settings file: {path.resolve()}")
        print("Edit it (at least the subreddit) and run again, or pass CLI flags like:")
        print("  python scraper.py -s askreddit --limit 25 --min-upvotes 100")
        sys.exit(0)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a JSON object at the top level")

    overrides = overrides or {}

    def pick(override_key, *json_keys, default):
        if overrides.get(override_key) is not None:
            return overrides[override_key]
        return _get(data, *json_keys, default=default)

    s = Settings(settings_path=path)
    s.subreddit = str(pick("subreddit", "subreddit", default=DEFAULT_SETTINGS["subreddit"])).strip().lstrip("/")
    if s.subreddit.lower().startswith("r/"):
        s.subreddit = s.subreddit[2:]
    s.sort = str(pick("sort", "sort", default="top")).lower()
    s.time_range = str(pick("time_range", "time_range", default="week")).lower()
    s.post_limit = int(pick("post_limit", "post_limit", default=25))

    min_up = pick("min_upvotes", "post_filters", "min_upvotes", default=None)
    max_up = pick("max_upvotes", "post_filters", "max_upvotes", default=None)
    s.min_upvotes = int(min_up) if min_up is not None else None
    s.max_upvotes = int(max_up) if max_up is not None else None

    s.after_date = _parse_date(pick("after_date", "post_filters", "after_date", default=None), "after_date")
    s.before_date = _parse_date(
        pick("before_date", "post_filters", "before_date", default=None), "before_date", end_of_day=True
    )

    s.comments_enabled = bool(pick("comments_enabled", "comments", "enabled", default=True))
    s.comment_min_upvotes = int(pick("comment_min_upvotes", "comments", "min_upvotes", default=10))
    s.comment_max_per_post = int(pick("comment_max_per_post", "comments", "max_per_post", default=20))

    s.output_directory = str(pick("output_directory", "output", "directory", default="output"))
    s.csv = bool(pick("csv", "output", "csv", default=False))
    s.request_delay_seconds = float(
        pick("request_delay_seconds", "request_delay_seconds", default=1.5)
    )
    s.transport = str(pick("transport", "transport", default="auto")).lower()

    _validate(s)
    return s


def _validate(s: Settings) -> None:
    if not s.subreddit:
        raise ConfigError("subreddit must not be empty")
    if s.sort not in VALID_SORTS:
        raise ConfigError(f'sort must be one of {VALID_SORTS}, got "{s.sort}"')
    if s.time_range not in VALID_TIME_RANGES:
        raise ConfigError(f'time_range must be one of {VALID_TIME_RANGES}, got "{s.time_range}"')
    if s.post_limit < 1:
        raise ConfigError("post_limit must be at least 1")
    if s.min_upvotes is not None and s.max_upvotes is not None and s.min_upvotes > s.max_upvotes:
        raise ConfigError("min_upvotes cannot be greater than max_upvotes")
    if s.after_date and s.before_date and s.after_date > s.before_date:
        raise ConfigError("after_date cannot be later than before_date")
    if s.comment_min_upvotes < 0 or s.comment_max_per_post < 0:
        raise ConfigError("comment filters must not be negative")
    if s.request_delay_seconds < 0:
        raise ConfigError("request_delay_seconds must not be negative")
    if s.transport not in VALID_TRANSPORTS:
        raise ConfigError(f'transport must be one of {VALID_TRANSPORTS}, got "{s.transport}"')
