# Changelog

All notable changes to Onyx are documented here. Created by NeoZ.

The format is based on [Keep a Changelog](https://keepachangelog.com/).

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
