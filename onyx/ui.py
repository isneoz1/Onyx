"""Terminal presentation.

Onyx uses `rich <https://github.com/Textualize/rich>`_ when it is installed for
a polished transcript — coloured panels, tool cards, a status line — and falls
back to clean plain-text output when it is not, so the agent always runs.

The UI is a thin, well-defined surface (``info``/``warn``/``error``,
``assistant_*`` streaming, ``tool_call``/``tool_result``, ``status``,
``confirm``) so the agent core never touches a terminal directly and stays
testable with a silent UI.
"""

from __future__ import annotations

import sys
import time
from typing import Any

from . import __author__, __version__
from .banner import ASCII, TAGLINE, boot_lines

# A short violet gradient for the banner, one colour per ASCII row.
GRADIENT = ["#6d28d9", "#7c3aed", "#8b5cf6", "#a855f7", "#c084fc"]

try:  # pragma: no cover - presentation only
    from rich.console import Console
    from rich.panel import Panel
    from rich.text import Text
    from rich.table import Table
    from rich.markdown import Markdown
    from rich.rule import Rule
    _HAS_RICH = True
except Exception:  # pragma: no cover
    _HAS_RICH = False

# Onyx palette: deep violet + obsidian.
ACCENT = "#8b5cf6"
ACCENT2 = "#a855f7"
DIM = "grey50"
OK = "#22c55e"
ERR = "#ef4444"
WARN = "#f59e0b"


class BaseUI:
    """No-op UI. Useful for tests and ``-p`` quiet mode."""

    quiet = True
    plain = True

    def banner(self) -> None: ...
    def boot(self) -> None: ...
    def info(self, msg: str) -> None: ...
    def warn(self, msg: str) -> None: ...
    def error(self, msg: str) -> None: ...
    def rule(self, label: str = "") -> None: ...
    def user_echo(self, text: str) -> None: ...
    def assistant_start(self) -> None: ...
    def assistant_text(self, delta: str) -> None: ...
    def assistant_end(self, full_text: str = "") -> None: ...
    def tool_call(self, name: str, args: dict) -> None: ...
    def tool_result(self, name: str, content: str, ok: bool = True) -> None: ...
    def status(self, info: dict) -> None: ...
    def confirm(self, kind: str, detail: str) -> bool:
        return False

    def print(self, text: str = "") -> None: ...


class PlainUI(BaseUI):
    """Dependency-free text UI."""

    quiet = False
    plain = True

    def __init__(self, stream=None):
        self.out = stream or sys.stdout
        self._streaming = False

    def _w(self, text: str = "") -> None:
        self.out.write(text + "\n")
        self.out.flush()

    def banner(self) -> None:
        self._w(ASCII)
        self._w(f"  {TAGLINE}")
        self._w(f"  v{__version__}  ·  created by {__author__}")
        self._w()

    def boot(self) -> None:
        for line in boot_lines():
            self._w(f"  [ok] {line}")

    def info(self, msg: str) -> None:
        self._w(f"· {msg}")

    def warn(self, msg: str) -> None:
        self._w(f"! {msg}")

    def error(self, msg: str) -> None:
        self._w(f"x {msg}")

    def rule(self, label: str = "") -> None:
        self._w("-" * 60 + (f" {label}" if label else ""))

    def user_echo(self, text: str) -> None:
        self._w(f"\n> {text}")

    def assistant_start(self) -> None:
        self.out.write("\n")
        self._streaming = True

    def assistant_text(self, delta: str) -> None:
        self.out.write(delta)
        self.out.flush()

    def assistant_end(self, full_text: str = "") -> None:
        if self._streaming:
            self.out.write("\n")
            self.out.flush()
        self._streaming = False

    def tool_call(self, name: str, args: dict) -> None:
        rendered = ", ".join(f"{k}={_short(v)}" for k, v in args.items())
        self._w(f"\n  [tool] {name}({rendered})")

    def tool_result(self, name: str, content: str, ok: bool = True) -> None:
        tag = "ok" if ok else "error"
        preview = content if len(content) < 1200 else content[:1200] + " …"
        self._w(f"  [{tag}] {name}:")
        for line in preview.splitlines():
            self._w(f"    {line}")

    def status(self, info: dict) -> None:
        self._w(
            f"[{info.get('provider')}:{info.get('model')} · {info.get('mode')} · "
            f"{info.get('tokens', 0):,} tok · ~${info.get('cost', 0.0):.4f}]"
        )

    def confirm(self, kind: str, detail: str) -> bool:
        try:
            ans = input(f"  approve {kind}: {_short(detail, 200)} ? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        return ans in ("y", "yes")

    def print(self, text: str = "") -> None:
        self._w(text)


class RichUI(BaseUI):  # pragma: no cover - visual
    quiet = False
    plain = False

    def __init__(self):
        self.console = Console()
        self._streaming = False

    def banner(self) -> None:
        art = Text()
        rows = [ln for ln in ASCII.split("\n") if ln.strip()]
        for i, row in enumerate(rows):
            art.append(row + "\n", style=f"bold {GRADIENT[i % len(GRADIENT)]}")
        sub = Text(f"\n{TAGLINE}\nv{__version__}  ·  created by {__author__}", style=DIM)
        self.console.print(Panel.fit(Text.assemble(art, sub), border_style=ACCENT, padding=(0, 2)))

    def boot(self) -> None:
        animate = sys.stdout.isatty()
        for line in boot_lines():
            self.console.print(Text.assemble(("  › ", DIM), (f"{line:<20}", "white"), ("✓", OK)))
            if animate:
                time.sleep(0.06)

    def info(self, msg: str) -> None:
        self.console.print(f"[{DIM}]·[/] {msg}")

    def warn(self, msg: str) -> None:
        self.console.print(f"[{WARN}]![/] {msg}")

    def error(self, msg: str) -> None:
        self.console.print(f"[{ERR}]✗[/] {msg}")

    def rule(self, label: str = "") -> None:
        self.console.print(Rule(label, style=ACCENT))

    def user_echo(self, text: str) -> None:
        self.console.print()
        self.console.print(Text("❯ ", style=f"bold {ACCENT2}") + Text(text, style="bold white"))

    def assistant_start(self) -> None:
        self.console.print()
        self._streaming = True

    def assistant_text(self, delta: str) -> None:
        self.console.out(delta, highlight=False, end="")

    def assistant_end(self, full_text: str = "") -> None:
        if self._streaming:
            self.console.print()
        self._streaming = False

    def tool_call(self, name: str, args: dict) -> None:
        body = Text.assemble((f"{name}", f"bold {ACCENT}"), ("  ", ""),
                             (" ".join(f"{k}={_short(v)}" for k, v in args.items()), DIM))
        self.console.print(Panel(body, title="tool", title_align="left",
                                 border_style=ACCENT, padding=(0, 1)))

    def tool_result(self, name: str, content: str, ok: bool = True) -> None:
        style = OK if ok else ERR
        preview = content if len(content) < 2000 else content[:2000] + " …"
        self.console.print(Panel(Text(preview, style="white"),
                                 title=f"[{style}]{'✓' if ok else '✗'} {name}[/]",
                                 title_align="left", border_style=style, padding=(0, 1)))

    def status(self, info: dict) -> None:
        table = Table.grid(padding=(0, 2))
        table.add_row(
            Text(f"{info.get('provider')}:{info.get('model')}", style=ACCENT),
            Text(f"mode {info.get('mode')}", style=DIM),
            Text(f"{info.get('tokens', 0):,} tok", style=DIM),
            Text(f"~${info.get('cost', 0.0):.4f}", style=OK),
        )
        self.console.print(table)

    def confirm(self, kind: str, detail: str) -> bool:
        self.console.print(Panel(Text(_short(detail, 400)),
                                 title=f"[{WARN}]approve {kind}?[/]",
                                 border_style=WARN, padding=(0, 1)))
        try:
            ans = self.console.input("  [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        return ans in ("y", "yes")

    def print(self, text: str = "") -> None:
        self.console.print(text)

    def markdown(self, text: str) -> None:
        self.console.print(Markdown(text))


def _short(value: Any, limit: int = 60) -> str:
    text = str(value).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"


def make_ui(plain: bool = False, quiet: bool = False) -> BaseUI:
    if quiet:
        return BaseUI()
    if plain or not _HAS_RICH:
        return PlainUI()
    return RichUI()
