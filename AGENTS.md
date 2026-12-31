# AGENTS.md

Guidance for AI coding agents (and humans) working in the Onyx repository.
Onyx is created by NeoZ.

## What this project is

A terminal AI coding agent, written in Python, with **zero required
third-party dependencies**. It also has an opt-in, ethics-first security
toolkit. Treat both parts with care.

## Invariants — do not break these

1. **No required dependencies.** The core must import and run on a clean
   Python 3.11+. `rich` is optional (guarded by a try/except in `ui.py`).
   Networking uses `urllib`/`socket`/`ssl` from the standard library.
2. **The agent loop is pure.** `onyx/agent.py` consumes a provider event stream
   and a `BaseUI`. It must not call the network or print directly.
3. **Every side effect goes through approval.** Writes and commands call
   `ctx.approval.allow_write` / `allow_command`. Filesystem access is confined
   to the workspace via `ToolContext.resolve` — never bypass it.
4. **Security stays ethical and scoped.** Network recon is gated by
   `onyx/security/scope.py`, which fails closed. Do not add exploitation,
   credential-attack, phishing, evasion, or unscoped-scanning features.

## Layout

- `onyx/cli.py` — entry point, `App` wiring, REPL, argument parsing.
- `onyx/agent.py` — the loop.
- `onyx/providers.py` — model backends + the event model.
- `onyx/tools.py` — tool registry and built-ins.
- `onyx/approval.py` — the safety gate.
- `onyx/security/` — scope, scan, recon, report, tools (opt-in).
- `tests/` — pytest, fully offline. Use `OfflineProvider(script=...)` to drive
  the agent deterministically.

## Workflow

- Run `python -m pytest` before and after changes; keep it green.
- Add tests for new tools, providers and commands.
- Keep the style consistent; prefer small, composable functions.
- Match existing docstrings: say *why*, not just *what*.

## Handy commands

```bash
python -m onyx                       # interactive
python -m onyx -p "task"             # one-shot
python -m onyx --security --scope scope.txt
python -m pytest -q
```
