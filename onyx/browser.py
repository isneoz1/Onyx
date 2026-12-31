"""A headless browser tool.

If Playwright (and a browser) is installed, ``browse`` renders the page with a
real engine — running its JavaScript — and can capture a screenshot. If it is
not installed, ``browse`` degrades gracefully to the standard-library page
reader in :mod:`onyx.webtools`, and says so. Nothing here is a hard dependency.

Enable the real engine with::

    pip install playwright && playwright install chromium
"""

from __future__ import annotations

from pathlib import Path

from .tools import Tool, ToolContext, ToolError
from .webtools import MAX_TEXT, UnsafeURL, ensure_safe_url, extract_text, _http_get


def playwright_available() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except Exception:
        return False


def render_page(url: str, screenshot_path: str | None = None,
                timeout: int = 30000, allow_local: bool = False) -> dict:
    """Render with Playwright. Raises RuntimeError if it cannot be used."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # pragma: no cover - depends on env
        raise RuntimeError(f"Playwright not installed: {exc}")
    ensure_safe_url(url, allow_local=allow_local)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, timeout=timeout, wait_until="domcontentloaded")
            title = page.title()
            html = page.content()
            shot = None
            if screenshot_path:
                Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=screenshot_path, full_page=True)
                shot = screenshot_path
            browser.close()
    except Exception as exc:  # pragma: no cover - depends on env
        raise RuntimeError(f"render failed: {exc}")
    page_text = extract_text(html)
    return {"title": title or page_text.title, "text": page_text.text, "screenshot": shot}


def build_browser_tools(allow_local: bool = False) -> list[Tool]:
    def _browse(args: dict, ctx: ToolContext) -> str:
        url = str(args.get("url", "")).strip()
        if not url:
            raise ToolError("provide a url")
        want_shot = bool(args.get("screenshot", False))
        try:
            ensure_safe_url(url, allow_local=allow_local)
        except UnsafeURL as exc:
            raise ToolError(str(exc))

        if playwright_available():
            shot_path = None
            if want_shot:
                shots = Path(ctx.workspace) / ".onyx" / "shots"
                shots.mkdir(parents=True, exist_ok=True)
                safe = "".join(c if c.isalnum() else "_" for c in url)[-60:]
                shot_path = str(shots / f"{safe or 'page'}.png")
            try:
                data = render_page(url, screenshot_path=shot_path, allow_local=allow_local)
                body = data["text"][:MAX_TEXT]
                out = f"# {data['title']}\n{url}\n\n{body}"
                if data.get("screenshot"):
                    out += f"\n\n[screenshot saved: {ctx.rel(Path(data['screenshot']))}]"
                return out
            except RuntimeError as exc:
                # fall through to text mode
                note = f"(headless render unavailable: {exc}; showing plain text)\n\n"
        else:
            note = ("(Playwright not installed — showing plain text. "
                    "`pip install playwright && playwright install chromium` for JS rendering.)\n\n")

        try:
            html = _http_get(url)
        except Exception as exc:
            raise ToolError(f"could not fetch {url}: {exc}")
        page = extract_text(html)
        head = f"# {page.title}\n{url}\n\n" if page.title else f"{url}\n\n"
        return note + head + page.text[:MAX_TEXT]

    return [
        Tool("browse",
             "Open a web page in a headless browser (renders JavaScript when Playwright is installed; "
             "optionally capture a screenshot) and return its readable text.",
             {"type": "object", "properties": {"url": {"type": "string"}, "screenshot": {"type": "boolean"}}, "required": ["url"]},
             _browse, writes=True),
    ]
