"""Playwright-based transport for networks where Reddit blocks plain HTTP.

Reddit's network-security layer 403s direct requests to the .json endpoints
(even from curl or headless browsers), but serves old.reddit.com HTML fine.
Once that page is loaded, same-origin fetch() calls from inside the page reach
the .json endpoints normally — so this transport loads old.reddit.com once and
routes every JSON request through the page's JavaScript context.
"""

from urllib.parse import urlencode

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

FETCH_JS = """async (url) => {
    const r = await fetch(url, {credentials: 'include'});
    return {status: r.status, body: await r.text()};
}"""


class BrowserTransport:
    name = "browser (Playwright)"
    base_url = "https://old.reddit.com"

    def __init__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError(
                "Playwright is required for browser mode: pip install playwright "
                "&& playwright install chromium"
            )
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(
                headless=True, args=["--disable-blink-features=AutomationControlled"]
            )
            context = self._browser.new_context(
                user_agent=BROWSER_UA, viewport={"width": 1280, "height": 900}
            )
            self._page = context.new_page()
            resp = self._page.goto(
                f"{self.base_url}/", wait_until="domcontentloaded", timeout=60000
            )
            if not resp or resp.status != 200:
                status = resp.status if resp else "no response"
                raise RuntimeError(
                    f"could not load {self.base_url} in the browser (HTTP {status}) — "
                    "Reddit appears fully blocked from this network"
                )
        except Exception:
            self.close()
            raise

    def get(self, path: str, params: dict) -> tuple[int, str]:
        query = urlencode({k: v for k, v in params.items() if v is not None})
        result = self._page.evaluate(FETCH_JS, f"{path}?{query}")
        return result["status"], result["body"]

    def close(self):
        try:
            self._pw.stop()
        except Exception:
            pass
