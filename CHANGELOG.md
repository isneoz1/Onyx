# Changelog

All notable changes to Onyx are documented here. Created by NeoZ.

The format is based on [Keep a Changelog](https://keepachangelog.com/).

## [1.1.0] — 2026-12-31

A big capability release. Everything new degrades cleanly when an optional
backend is missing, and the core still needs no third-party packages.

### Added

- **Web**: `web_search` (keyless, DuckDuckGo), `fetch_url` (readable text,
  SSRF-guarded), and `browse` (headless rendering + screenshots via Playwright
  when installed, else a text fallback).
- **Media**: `draw_image` (SVG/HTML → PNG when a renderer is available),
  `generate_image` (OpenAI Images), `speak` (OS text-to-speech), `video_info`
  (ffprobe).
- **Skills**: reusable `.md` instruction bundles with progressive disclosure
  (`list_skills` / `use_skill`, `/skills`).
- **Reasoning effort**: `/effort` and `--effort` mapped to per-provider params
  (Anthropic thinking budget, OpenAI reasoning_effort, token scaling).
- **Auto-compact**: long conversations are summarised to stay within the token
  budget; `/compact` to force it.
- **Background jobs**: `/bg`, `/jobs`, `/job` run tasks on their own threads.
- **Google Gemini** provider (native Messages translation + SSE streaming).
- **Web UI**: `onyx serve` / `--web`, a dependency-free local SSE chat.
- **Self-update**: `onyx --update` / `/update` (git pull or pip).
- **Discord Rich Presence** (optional).
- 37 new tests (127 total).

## [1.0.0] — 2026-12-31

The first release. A from-scratch terminal coding agent.

### Added

- **Agent core** — a provider-agnostic think → call tool → observe loop with an
  iteration guard and clean turn results.
- **Providers** — Anthropic (Messages API), OpenAI (Chat Completions), any
  OpenAI-compatible endpoint, a local-model preset, and a deterministic offline
  provider. Streaming over the Python standard library only (no required deps).
- **Tools** — `read_file`, `write_file`, `edit_file`, `list_dir`, `glob`,
  `grep`, `run_command`, `finish`, all confined to the workspace.
- **Approval layer** — `readonly` / `ask` / `auto` modes, always-confirm
  detection of dangerous commands, and an audit trail.
- **Sessions** — auto-save, `/save`, `/sessions`, `/resume`, `--continue`.
- **Memory** — persistent operator name/facts/preferences.
- **Usage** — token counting and an estimated-cost meter with per-model
  breakdown.
- **MCP** — a minimal stdio client that exposes external MCP tools to the agent.
- **UI** — a `rich` terminal interface with a plain-text fallback.
- **Ethical security toolkit** (opt-in) — a fail-closed authorisation scope,
  static code review, secret scanning, dependency audit, scoped benign
  reconnaissance (HTTP headers, TLS, DNS, bounded port checks) and Markdown
  reporting.
- **Tests** — 90 fully-offline tests.
- **Docs** — README, SECURITY, CONTRIBUTING, example config and scope files.

[1.0.0]: https://github.com/isneoz1/Onyx/releases/tag/v1.0.0
