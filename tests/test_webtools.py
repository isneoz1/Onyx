from __future__ import annotations

import pytest

from onyx.webtools import (
    UnsafeURL,
    ensure_safe_url,
    extract_text,
    parse_ddg_html,
)

DDG_HTML = """
<table>
  <tr><td><a rel="nofollow" href="https://direct.example/" class='result-link'>Direct Result</a></td></tr>
  <tr><td class='result-snippet'>First snippet about the page.</td></tr>
  <tr><td><a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fredirect.example%2Fpage&rut=x" class='result-link'>Redirect Result</a></td></tr>
  <tr><td class='result-snippet'>Second snippet.</td></tr>
</table>
"""

PAGE_HTML = """
<html><head><title>My Page</title><style>.x{color:red}</style></head>
<body><h1>Heading</h1><p>First paragraph.</p>
<script>var evil = 1;</script>
<a href="https://link.example/">a link</a>
<p>Second paragraph.</p></body></html>
"""


def test_parse_ddg_decodes_redirect():
    results = parse_ddg_html(DDG_HTML)
    assert len(results) == 2
    assert results[0].title == "Direct Result"
    assert results[0].url == "https://direct.example/"
    assert "snippet" in results[0].snippet.lower()
    # the second result's URL is wrapped in a uddg redirect and must be decoded
    assert results[1].url == "https://redirect.example/page"


def test_extract_text_strips_script_and_style():
    page = extract_text(PAGE_HTML)
    assert page.title == "My Page"
    assert "First paragraph." in page.text
    assert "Second paragraph." in page.text
    assert "evil" not in page.text
    assert "color:red" not in page.text
    assert ("a link", "https://link.example/") in page.links


def test_ensure_safe_url_rejects_non_http():
    with pytest.raises(UnsafeURL):
        ensure_safe_url("file:///etc/passwd")
    with pytest.raises(UnsafeURL):
        ensure_safe_url("ftp://example.com/x")


def test_ensure_safe_url_rejects_private_ip():
    with pytest.raises(UnsafeURL):
        ensure_safe_url("http://127.0.0.1/admin")
    with pytest.raises(UnsafeURL):
        ensure_safe_url("http://10.0.0.1/")


def test_ensure_safe_url_allows_public_ip_literal():
    # public IP literal, no DNS needed
    assert ensure_safe_url("http://93.184.216.34/") == "http://93.184.216.34/"


def test_allow_local_bypasses_guard():
    assert ensure_safe_url("http://127.0.0.1/", allow_local=True)
