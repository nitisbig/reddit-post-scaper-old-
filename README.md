# Reddit Post Scraper

Scrapes posts and comments from any subreddit using Reddit's **free public JSON endpoints** — no API key, no login, no paid services. Filter by upvotes and date, save results as JSON (and optionally CSV).

## Setup

Requires Python 3.10+.

```
pip install -r requirements.txt
playwright install chromium
```

The second command downloads the Chromium browser used by the fallback transport (see *How it connects* below). If Reddit's plain endpoints work on your network you can skip it.

## Usage

First run creates a default `settings.json` for you to edit:

```
python scraper.py
```

Then run with settings from the file, or override anything on the command line:

```
python scraper.py -s askreddit --limit 25 --min-upvotes 500 --csv
python scraper.py -s python --sort top --time month --after 2026-06-01
python scraper.py -s news --sort new --no-comments
```

Each run writes a timestamped file to `output/`, e.g. `output/askreddit_20260705-153000.json` — re-running never overwrites previous results.

### Options

| Flag | Meaning |
|---|---|
| `-s, --subreddit` | Subreddit name (without `r/`) |
| `--sort` | `top` / `hot` / `new` |
| `--time` | Time range for `top`: `hour` / `day` / `week` / `month` / `year` / `all` |
| `--limit` | Number of **matching** posts to collect (the goal) |
| `--min-upvotes` / `--max-upvotes` | Keep posts inside this score range |
| `--after` / `--before` | Date range, `YYYY-MM-DD` |
| `--no-comments` | Skip comments entirely |
| `--comment-min-upvotes` | Keep comments with at least this score |
| `--comment-limit` | Max comments kept per post (top-scored across the whole thread) |
| `--csv` | Also write a flat posts-only CSV (Excel-friendly) |
| `--transport` | `auto` (default) / `requests` / `browser` — see *How it connects* |
| `-o, --output-dir` | Output directory (default `output`) |
| `--settings` | Path to an alternative settings file |

## settings.json

```json
{
  "subreddit": "python",
  "sort": "top",
  "time_range": "week",
  "post_limit": 25,
  "post_filters": {
    "min_upvotes": 100,
    "max_upvotes": null,
    "after_date": null,
    "before_date": null
  },
  "comments": {
    "enabled": true,
    "min_upvotes": 10,
    "max_per_post": 20
  },
  "output": {
    "directory": "output",
    "csv": false
  },
  "request_delay_seconds": 1.5,
  "transport": "auto"
}
```

`null` means "no limit". Dates are `"YYYY-MM-DD"`. CLI flags always win over the file.

## Output format

JSON contains a `metadata` block (what was scraped, when, with which filters) and a `posts` list. Each post has id, title, author, score, upvote ratio, created time, url, permalink, selftext, flair, and a nested `comments` tree (each comment: author, score, body, replies). The CSV contains one flat row per post (no comments).

## Automating runs

The scraper is a single re-runnable command, so scheduling it is just a Windows Task Scheduler job:

1. Open **Task Scheduler** → Create Basic Task.
2. Trigger: daily/weekly as you like.
3. Action: *Start a program* → Program: `python`, Arguments: `scraper.py`, Start in: this folder's full path.

Each run reads `settings.json` and writes a new timestamped file.

## How it connects

Reddit blocks direct HTTP requests to its `.json` endpoints on some networks ("You've been blocked by network security"). The scraper handles this automatically:

- **`requests` transport** — plain HTTP to `www.reddit.com/*.json`. Fastest, used first.
- **`browser` transport** — a headless Chromium (Playwright) loads `old.reddit.com` once, then fetches the same `.json` endpoints from *inside* the page, which passes Reddit's network check. Slower to start (~5s) but works on blocked networks.
- **`auto`** (default) — tries `requests`; on a 403 block it switches to `browser` and retries.

If your network is known-blocked, set `"transport": "browser"` in `settings.json` to skip the failed attempt.

## Notes & limits

- Reddit's public endpoints are rate-limited for anonymous clients. The scraper waits `request_delay_seconds` between requests and retries with backoff on `429`/server errors. If you scrape aggressively you may get temporarily blocked — wait a few minutes.
- Reddit listings return at most ~1000 posts, so very deep historical scrapes aren't possible; date filters apply within what the listing returns.
