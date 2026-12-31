<div align="center">

# ◼ ONYX

**An autonomous coding agent that lives in your terminal.**

Onyx reads your repo, runs commands, writes and edits files, chases down bugs
and keeps going until the job is done — while you watch it work, with a clean
transcript, live tool cards and a running cost meter.

**Created by NeoZ.**

![python](https://img.shields.io/badge/python-3.11%2B-8b5cf6?style=flat-square&labelColor=0d0d12)
![deps](https://img.shields.io/badge/required_deps-0-8b5cf6?style=flat-square&labelColor=0d0d12)
![tests](https://img.shields.io/badge/tests-90_passing-22c55e?style=flat-square&labelColor=0d0d12)
![platform](https://img.shields.io/badge/platform-win%20%7C%20macos%20%7C%20linux-8b5cf6?style=flat-square&labelColor=0d0d12)
![license](https://img.shields.io/badge/license-MIT-8b5cf6?style=flat-square&labelColor=0d0d12)

</div>

```
  ___  _   _ __   ____  __
 / _ \| \ | |\ \ / /\ \/ /
| | | |  \| | \ V /  \  /
| |_| | |\  |  | |   /  \
 \___/|_| \_|  |_|  /_/\_\
```

---

## Why Onyx

Onyx is a clean, modern terminal coding agent, built from scratch around four
promises:

- **It just runs.** Zero required third-party packages — only the Python
  standard library. `rich` is optional eye-candy; without it Onyx degrades to
  tidy plain text. One `git clone` and you are going.
- **It is safe by design.** Every file write and every shell command passes
  through a real approval layer. Tools cannot escape the workspace. Dangerous
  commands are confirmed even in auto mode.
- **It is provider-agnostic.** Anthropic, OpenAI, any OpenAI-compatible
  endpoint (OpenRouter, Together, Groq, vLLM…) or a fully local model (Ollama,
  LM Studio). Swap engines mid-session.
- **It is honest and testable.** A deterministic offline provider drives a
  90-test suite; the agent core never touches a network or a terminal directly.

Onyx is for building software — and, when you turn the key, for **authorised,
ethical security work**. See [Ethics & authorisation](#-ethics--authorisation).

---

## Install

```bash
git clone https://github.com/isneoz1/Onyx.git
cd Onyx
pip install -e .            # installs the `onyx` command
# optional, for the polished UI:  pip install rich
```

Or run it straight from the source tree without installing:

```bash
python -m onyx
```

Requires Python 3.11+ (uses the standard-library `tomllib`).

---

## Quick start

```bash
# Interactive shell (offline demo provider by default — configure a real one below)
onyx

# One-shot, scriptable: run a task and print the result
onyx -p "summarise what this project does"

# Point it at a project and give it a real model
export ANTHROPIC_API_KEY=sk-ant-...
onyx --provider anthropic --model claude-opus-4-8 -w ~/code/myapp

# Resume where you left off
onyx --continue
```

---

## Providers

Configure providers in `onyx.toml` (copy [`onyx.example.toml`](onyx.example.toml))
or point Onyx at any of the built-ins:

| Provider   | `kind`              | How to use                                            |
| ---------- | ------------------- | ----------------------------------------------------- |
| `anthropic`| `anthropic`         | `export ANTHROPIC_API_KEY=…` · `--provider anthropic` |
| `openai`   | `openai`            | `export OPENAI_API_KEY=…` · `--provider openai`       |
| `compat`   | `openai-compatible` | set `base_url` + `ONYX_API_KEY` (OpenRouter, Groq, …) |
| `local`    | `openai-compatible` | Ollama / LM Studio on `localhost` — no key            |
| `offline`  | `offline`           | deterministic, no network — the default demo/testing  |

Switch at runtime with `/provider <name>` and `/model <name>`.

---

## The tools Onyx can use

| Tool | What it does |
| --- | --- |
| `read_file` | Read a text file (numbered lines, offset/limit for big files) |
| `write_file` | Create/overwrite a file *(approval-gated)* |
| `edit_file` | Exact-snippet replace, unique-match enforced *(approval-gated)* |
| `list_dir` | List a directory |
| `glob` | Find files by glob pattern |
| `grep` | Regex search across the tree |
| `run_command` | Run a shell command *(approval-gated; dangerous ones always confirmed)* |
| `finish` | End the turn with a summary |

Plus any tools exposed by connected **MCP** servers (as `<server>.<tool>`), and
the **security** tools below when you enable them.

---

## Approval modes — the safety model

| Mode | Reads & search | Writes / edits | Shell commands |
| --- | --- | --- | --- |
| `readonly` | ✅ | ❌ blocked | ❌ blocked |
| `ask` *(default)* | ✅ | ⚠️ confirm each | ⚠️ confirm each |
| `auto` | ✅ | ✅ | ✅ (but **destructive commands still confirmed**) |

- No mode ever lets a tool read or write outside the workspace root.
- `rm -rf`, `git push --force`, `git reset --hard`, `curl … | sh`, `mkfs`,
  `shutdown`, recursive force-deletes and friends are **always** confirmed,
  even in `auto`.
- Every gated decision is recorded in an in-memory audit trail.

Set it with `--mode` or `/mode`.

---

## Sessions & memory

- Conversations auto-save to `.onyx/sessions/` after every turn.
  `/save [title]`, `/sessions`, `/resume <id>`, `--continue`, `--resume <id>`.
- Operator memory (`~/.onyx/memory.json`) lets Onyx remember your name and
  preferences across sessions. `/memory name NeoZ`, `/memory add <fact>`,
  `/memory pref language=French`, `/memory forget <text>`.

---

## MCP (Model Context Protocol)

Declare servers in `onyx.toml` and Onyx launches them over stdio, lists their
tools and hands them to the model:

```toml
[mcp_servers.filesystem]
command = "npx"
args = ["-y", "@modelcontextprotocol/server-filesystem", "."]
```

`/mcp` shows what is connected.

---

## 🛡 Ethical security toolkit

Onyx ships an **opt-in** toolkit for people doing **authorised** security work.
Turn it on with `--security` (static analysis) or `--scope <file>` (also enables
scoped network recon).

**Static analysis (always safe, local-only):**

- `sec_code_review` — flags insecure patterns (eval/exec, `shell=True`, disabled
  TLS verification, weak hashes, SQL built by string formatting, `DEBUG=True`, …).
- `sec_secret_scan` — finds committed credentials (AWS keys, private keys,
  tokens); matches are **redacted** in output.
- `sec_dep_audit` — runs `pip-audit` / `npm audit` when available.
- `sec_report` — writes a ranked Markdown report.

**Scoped network reconnaissance (only when an authorised scope is defined):**

- `sec_http_headers` — one GET; reports present/missing HTTP security headers.
- `sec_tls_info` — one handshake; certificate subject/issuer/validity/SANs.
- `sec_dns` — resolve an in-scope host.
- `sec_port_check` — bounded TCP-connect reachability on a short, explicit port
  list of a single in-scope host (no range scanning).

### The scope is the point

```bash
cp scope.example.txt scope.txt   # list ONLY what you may test
onyx --scope scope.txt
```

The scope **fails closed**: with no authorised targets, no network action is
offered at all. Every recon call re-checks the scope and refuses anything
outside it. `/scope` shows the current boundary.

> Onyx deliberately does **not** include exploitation frameworks, credential
> attacks, phishing, fake-identity tooling, detection evasion, or any mass /
> unscoped activity. It is a tool for defenders and for testers who have
> permission. See [SECURITY.md](SECURITY.md).

---

## Command reference

```
/help              show help                /save [title]     save session
/model <name>      switch model             /sessions         list sessions
/provider <name>   switch provider          /resume <id>      resume a session
/mode <mode>       readonly|ask|auto        /clear            fresh conversation
/tools             list tools               /config           show config
/usage             tokens & estimated cost  /mcp              MCP servers
/memory ...        operator memory          /scope            authorised scope
/quit              exit
```

---

## Architecture

```
onyx/
├── cli.py          entry point, the App wiring, the REPL
├── agent.py        the think → call tool → observe loop (provider-agnostic)
├── providers.py    anthropic / openai / openai-compatible / offline (stdlib HTTP)
├── tools.py        tool registry + built-ins, workspace-confined
├── approval.py     the safety gate (modes, dangerous-command detection, audit)
├── messages.py     message & tool-call primitives (JSON-serialisable)
├── config.py       TOML + env + CLI resolution
├── session.py      save/resume conversations
├── memory.py       operator memory
├── usage.py        token & cost accounting
├── commands.py     slash commands
├── mcp.py          minimal MCP stdio client
├── banner.py       ASCII banner
├── ui.py           rich UI with a plain-text fallback
└── security/       scope · scan · recon · report · tools  (opt-in)
tests/              90 tests, fully offline
```

Design notes:

- **The loop is pure.** `agent.py` consumes a provider event stream and calls a
  UI interface — both are swappable, which is why it is trivially testable.
- **The gate is real.** `approval.py` is not advisory; tools ask it and obey.
- **Fail closed.** Unknown provider → offline. Empty security scope → no recon.

---

## Development

```bash
pip install pytest rich
python -m pytest          # 90 tests, all offline, ~2s
python -m onyx --help
```

Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Ethics & authorisation

Onyx can run commands and, when enabled, touch the network. With that comes
responsibility:

- Point it only at code and systems **you own or are explicitly authorised to
  work on**. For security testing, that means written permission and a defined
  scope.
- The security toolkit is intentionally **defensive and reconnaissance-only**,
  and enforced by a scope that fails closed. It will not help with intrusion,
  and neither will the agent.
- You are responsible for how you use it, and for complying with the law and
  with any engagement rules that apply to you.

---

## Credits

**Onyx is designed and created by NeoZ** ([`@isneoz1`](https://github.com/isneoz1)),
and lives at [`github.com/isneoz1/Onyx`](https://github.com/isneoz1/Onyx).

It is an original, from-scratch project: a terminal coding agent built around a
real approval model, a provider-agnostic core and an ethics-first, opt-in
security toolkit — written in Python with no required third-party dependencies.

Licensed under the [MIT License](LICENSE) · © 2026 NeoZ.
