#!/usr/bin/env python3
"""Generate Onyx's README graphics as self-contained SVG.

No dependencies: this writes plain SVG text. Run it from the repo root::

    python docs/gen_graphics.py

It (re)creates:
    docs/hero.svg      the wordmark hero banner
    docs/terminal.svg  a mock Onyx terminal session

Created by NeoZ.
"""

from __future__ import annotations

import html
from pathlib import Path

OBSIDIAN = "#0b0b10"
PANEL = "#15151f"
STROKE = "#262636"
INK = "#e8e8f0"
DIM = "#8a8a9a"
ACCENT = "#8b5cf6"
ACCENT2 = "#a855f7"
OK = "#22c55e"
WARN = "#f59e0b"
MONO = "ui-monospace,'SF Mono',SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
SANS = "'Inter','Segoe UI',system-ui,-apple-system,sans-serif"


def esc(s: str) -> str:
    return html.escape(s, quote=True)


# --------------------------------------------------------------------------
# Hero
# --------------------------------------------------------------------------

def render_hero() -> str:
    W, H = 840, 260
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Onyx">
  <defs>
    <linearGradient id="violet" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{ACCENT2}"/>
      <stop offset="1" stop-color="#6d28d9"/>
    </linearGradient>
    <radialGradient id="glow" cx="18%" cy="12%" r="80%">
      <stop offset="0" stop-color="#241a3a"/>
      <stop offset="1" stop-color="{OBSIDIAN}"/>
    </radialGradient>
    <style>
      @keyframes pulse {{ 0%,100% {{ opacity:.55 }} 50% {{ opacity:1 }} }}
      .accent {{ animation: pulse 3.2s ease-in-out infinite }}
    </style>
  </defs>
  <rect width="{W}" height="{H}" rx="18" fill="url(#glow)"/>
  <rect x="1" y="1" width="{W-2}" height="{H-2}" rx="17" fill="none" stroke="{STROKE}"/>
  <rect class="accent" x="60" y="60" width="54" height="54" rx="10" fill="url(#violet)"/>
  <text x="132" y="112" font-family="{SANS}" font-size="78" font-weight="800"
        letter-spacing="6" fill="url(#violet)">ONYX</text>
  <text x="62" y="170" font-family="{SANS}" font-size="22" fill="{INK}">
    An autonomous coding agent that lives in your terminal.</text>
  <text x="62" y="205" font-family="{MONO}" font-size="15" fill="{DIM}">
    created by NeoZ   ·   v1.1.0   ·   zero required dependencies   ·   MIT</text>
  <rect x="62" y="224" width="300" height="3" rx="1.5" fill="url(#violet)"/>
</svg>
"""


# --------------------------------------------------------------------------
# Terminal
# --------------------------------------------------------------------------

def _tspan(text: str, color: str, bold: bool = False) -> str:
    weight = ' font-weight="700"' if bold else ""
    return f'<tspan fill="{color}"{weight}>{esc(text)}</tspan>'


def render_terminal() -> str:
    W, H = 900, 560
    x = 30
    y = 86
    lh = 25
    lines: list[str] = []

    def line(y: int, *spans: str) -> str:
        return f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="14.5" xml:space="preserve">{"".join(spans)}</text>'

    rows = [
        [_tspan("◼ ONYX", ACCENT2, True), _tspan("  v1.1.0 · created by NeoZ", DIM)],
        [],
        [_tspan("onyx › ", ACCENT2, True), _tspan("refactor the auth module and add tests", INK)],
        [],
        [_tspan("I'll read the module, extract the token logic, then add tests.", INK)],
        [],
    ]
    out = []
    cy = y
    for row in rows:
        if row:
            out.append(line(cy, *row))
        cy += lh

    # tool card 1
    card_y = cy
    out.append(f'<rect x="{x-8}" y="{card_y-17}" width="{W-2*(x-8)}" height="46" rx="8" fill="#0f1016" stroke="{STROKE}"/>')
    out.append(line(card_y, _tspan("● ", ACCENT), _tspan("read_file", ACCENT, True), _tspan("  path=auth/tokens.py", DIM)))
    out.append(line(card_y + lh - 3, _tspan("  142 lines · def issue_token, def verify …", DIM)))
    cy = card_y + 2 * lh + 10

    # tool card 2
    card_y = cy
    out.append(f'<rect x="{x-8}" y="{card_y-17}" width="{W-2*(x-8)}" height="46" rx="8" fill="#0f1016" stroke="{STROKE}"/>')
    out.append(line(card_y, _tspan("✓ ", OK), _tspan("edit_file", ACCENT, True), _tspan("  auth/tokens.py  (1 replacement)", DIM)))
    out.append(line(card_y + lh - 3, _tspan("  + parameterised expiry, constant-time compare", OK)))
    cy = card_y + 2 * lh + 10

    # tool card 3
    card_y = cy
    out.append(f'<rect x="{x-8}" y="{card_y-17}" width="{W-2*(x-8)}" height="46" rx="8" fill="#0f1016" stroke="{STROKE}"/>')
    out.append(line(card_y, _tspan("✓ ", OK), _tspan("run_command", ACCENT, True), _tspan("  pytest -q", DIM)))
    out.append(line(card_y + lh - 3, _tspan("  [exit 0 · 0.6s]  14 passed", OK)))
    cy = card_y + 2 * lh + 12

    out.append(line(cy, _tspan("Done. Extracted token logic and added 14 tests — all green.", INK)))
    cy += lh + 6
    out.append(line(cy, _tspan("onyx › ", ACCENT2, True), _tspan("▊", INK)))

    # status bar
    sb = H - 34
    status = (f'<rect x="12" y="{sb}" width="{W-24}" height="26" rx="6" fill="#0f1016" stroke="{STROKE}"/>'
              f'<text x="24" y="{sb+18}" font-family="{MONO}" font-size="12.5">'
              + _tspan("anthropic:claude-opus", ACCENT)
              + _tspan("   mode auto", DIM)
              + _tspan("   12,480 tok", DIM)
              + _tspan("   ~$0.0841", OK)
              + "</text>")

    dots = (f'<circle cx="28" cy="24" r="6" fill="#ff5f57"/>'
            f'<circle cx="50" cy="24" r="6" fill="#febc2e"/>'
            f'<circle cx="72" cy="24" r="6" fill="#28c840"/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="An Onyx terminal session">
  <rect width="{W}" height="{H}" rx="12" fill="{PANEL}"/>
  <rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="none" stroke="{STROKE}"/>
  <rect x="0" y="0" width="{W}" height="48" rx="12" fill="#121019"/>
  <rect x="0" y="36" width="{W}" height="12" fill="#121019"/>
  {dots}
  <text x="{W//2}" y="30" text-anchor="middle" font-family="{MONO}" font-size="13" fill="{DIM}">onyx — ~/acme-api</text>
  {''.join(out)}
  {status}
</svg>
"""


def main() -> None:
    docs = Path(__file__).resolve().parent
    (docs / "hero.svg").write_text(render_hero(), encoding="utf-8")
    (docs / "terminal.svg").write_text(render_terminal(), encoding="utf-8")
    print("wrote docs/hero.svg and docs/terminal.svg")


if __name__ == "__main__":
    main()
