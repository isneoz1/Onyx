"""Web search and page reading.

Two tools for the agent:

* ``web_search`` — a keyless search via DuckDuckGo's HTML endpoint, parsed into
  title / url / snippet rows. If a ``[web] search_api`` key is configured it
  can use Brave or SerpAPI instead.
* ``fetch_url``  — fetch a page and return its title, readable text and top
  links, with scripts and styles stripped.

Both use only the standard library. A small SSRF guard refuses non-HTTP(S)
schemes and, by default, hosts that resolve to private / loopback / reserved
addresses — important because a coding agent may be pointed at a URL by
untrusted page content.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser

from .tools import Tool, ToolContext, ToolError

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/121.0 Safari/537.36")
TIMEOUT = 15
MAX_TEXT = 12_000
SEARCH_ENDPOINT = "https://lite.duckduckgo.com/lite/"


# --------------------------------------------------------------------------
# SSRF guard
# --------------------------------------------------------------------------

class UnsafeURL(ValueError):
    pass


def ensure_safe_url(url: str, allow_local: bool = False) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL(f"only http/https URLs are allowed (got {parts.scheme or 'none'})")
    host = parts.hostname or ""
    if not host:
        raise UnsafeURL("URL has no host")
    if allow_local:
        return url
    addrs: list[str] = []
    try:
        ip = ipaddress.ip_address(host)
        addrs = [str(ip)]
    except ValueError:
        try:
            addrs = [info[4][0] for info in socket.getaddrinfo(host, None)]
        except socket.gaierror:
            addrs = []
    for addr in addrs:
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise UnsafeURL(f"refusing to fetch a non-public address ({addr})")
    return url


def _http_get(url: str, timeout: int = TIMEOUT, data: bytes | None = None) -> str:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read(2_000_000)
    return raw.decode(charset, errors="replace")


# --------------------------------------------------------------------------
# HTML -> text
# --------------------------------------------------------------------------

@dataclass
class PageText:
    title: str
    text: str
    links: list[tuple[str, str]]  # (text, href)


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self._in_a = False
        self._href = ""
        self._a_text: list[str] = []
        self.title = ""
        self.chunks: list[str] = []
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a":
            self._in_a = True
            self._href = dict(attrs).get("href", "") or ""
            self._a_text = []
        elif tag in ("p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "section"):
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "a":
            text = "".join(self._a_text).strip()
            if text and self._href and self._href not in ("#",):
                self.links.append((text[:80], self._href))
            self._in_a = False

    def handle_data(self, data):
        if self._skip_depth:
            return
        if self._in_title:
            self.title += data
            return
        if self._in_a:
            self._a_text.append(data)
        if data.strip():
            self.chunks.append(data)


def extract_text(html: str) -> PageText:
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        pass
    raw = "".join(parser.chunks)
    lines = [ln.strip() for ln in raw.splitlines()]
    text = "\n".join(ln for ln in lines if ln)
    # collapse runs of blank space
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return PageText(title=parser.title.strip(), text=text, links=parser.links)


# --------------------------------------------------------------------------
# DuckDuckGo results
# --------------------------------------------------------------------------

@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


class _DDGParser(HTMLParser):
    """Parses DuckDuckGo results from both the Lite and HTML endpoints.

    Lite:  <a class="result-link" href="URL">Title</a> ... <td class="result-snippet">...</td>
    HTML:  <a class="result__a" href="…uddg=URL">Title</a> ... <a class="result__snippet">…</a>
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._state = None       # "title" | "snippet"
        self._snippet_tag = ""
        self._href = ""
        self._buf: list[str] = []
        self.results: list[SearchResult] = []
        self._pending_title = ""
        self._pending_url = ""

    def _flush_pending(self, snippet: str = "") -> None:
        if self._pending_title:
            self.results.append(SearchResult(self._pending_title, self._pending_url, snippet))
        self._pending_title = ""
        self._pending_url = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "") or ""
        if tag == "a" and ("result-link" in cls or "result__a" in cls):
            self._flush_pending()  # emit a previous result that had no snippet
            self._state = "title"
            self._href = a.get("href", "") or ""
            self._buf = []
        elif "result-snippet" in cls or "result__snippet" in cls:
            self._state = "snippet"
            self._snippet_tag = tag
            self._buf = []

    def handle_endtag(self, tag):
        if self._state == "title" and tag == "a":
            self._pending_title = "".join(self._buf).strip()
            self._pending_url = _ddg_decode(self._href)
            self._state = None
        elif self._state == "snippet" and tag == self._snippet_tag:
            self._flush_pending("".join(self._buf).strip())
            self._state = None

    def handle_data(self, data):
        if self._state:
            self._buf.append(data)

    def close(self):
        super().close()
        self._flush_pending()


def _ddg_decode(href: str) -> str:
    if "uddg=" in href:
        q = urllib.parse.urlsplit(href).query
        params = urllib.parse.parse_qs(q)
        if "uddg" in params:
            return params["uddg"][0]
    if href.startswith("//"):
        return "https:" + href
    return href


def parse_ddg_html(html: str) -> list[SearchResult]:
    parser = _DDGParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass
    return parser.results


def web_search(query: str, limit: int = 8) -> list[SearchResult]:
    data = urllib.parse.urlencode({"q": query}).encode()
    html = _http_get(SEARCH_ENDPOINT, data=data)
    return parse_ddg_html(html)[:limit]


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------

def build_web_tools(allow_local: bool = False) -> list[Tool]:
    def _search(args: dict, ctx: ToolContext) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            raise ToolError("provide a search query")
        limit = int(args.get("limit", 8) or 8)
        try:
            results = web_search(query, limit=limit)
        except Exception as exc:
            raise ToolError(f"search failed: {exc}")
        if not results:
            return f"no results for {query!r}"
        return "\n".join(f"{i + 1}. {r.title}\n   {r.url}\n   {r.snippet}" for i, r in enumerate(results))

    def _fetch(args: dict, ctx: ToolContext) -> str:
        url = str(args.get("url", "")).strip()
        if not url:
            raise ToolError("provide a url")
        try:
            ensure_safe_url(url, allow_local=allow_local)
            html = _http_get(url)
        except UnsafeURL as exc:
            raise ToolError(str(exc))
        except Exception as exc:
            raise ToolError(f"could not fetch {url}: {exc}")
        page = extract_text(html)
        body = page.text[:MAX_TEXT]
        if len(page.text) > MAX_TEXT:
            body += f"\n… [truncated, {len(page.text) - MAX_TEXT} more chars]"
        head = f"# {page.title}\n{url}\n\n" if page.title else f"{url}\n\n"
        return head + body

    return [
        Tool("web_search", "Search the web (DuckDuckGo) and return titles, URLs and snippets.",
             {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]},
             _search),
        Tool("fetch_url", "Fetch a web page and return its title and readable text (scripts/styles stripped).",
             {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
             _fetch),
    ]
