# Contributing to Onyx

Thanks for your interest in Onyx (created by NeoZ). Contributions are welcome.

## Ground rules

- **Keep the core dependency-free.** Onyx must run on a clean Python 3.11+ with
  no third-party packages. `rich` is optional and must stay optional. Networking
  uses the standard library.
- **Keep the agent loop pure.** `agent.py` talks to a provider event stream and
  a UI interface, never directly to a socket or a terminal. Preserve that so it
  stays testable.
- **The approval gate is sacred.** Any new side-effecting tool must go through
  `ApprovalPolicy`. Filesystem tools must stay confined to the workspace.
- **Security stays ethical.** No exploitation, credential attacks, phishing,
  evasion, or unscoped network activity. Network features must be scope-gated.

## Getting set up

```bash
git clone https://github.com/isneoz1/Onyx.git
cd Onyx
pip install -e ".[dev]"
python -m pytest
```

## Adding a tool

1. Write a `run(args, ctx)` function; raise `ToolError` for clean failures.
2. Register a `Tool(...)` with a JSON-schema `parameters` block in
   `builtin_tools()` (or your own module).
3. Set `writes=True` and call `ctx.approval.allow_*` for anything with effects.
4. Add tests in `tests/`.

## Adding a provider

Implement `Provider.stream(messages, tools, ...)` yielding `TextDelta`,
`ToolCallEvent` and `UsageEvent`, wire it into `build_provider`, and add a
translation test like the existing ones.

## Pull requests

- Add or update tests; `python -m pytest` must stay green.
- Keep changes focused and the style consistent with the surrounding code.
- Describe the change and the reasoning in the PR body.
