"""Interactive slash commands.

Everything the operator can type that starts with ``/`` is handled here, kept
separate from the REPL plumbing so the command surface is easy to read, test
and extend. ``dispatch`` returns ``"continue"`` to keep the REPL running or
``"quit"`` to stop.
"""

from __future__ import annotations

import time
from typing import Any

from .config import MODES

HELP = """\
Onyx commands
  /help                 show this help
  /model <name>         switch the active model
  /provider <name>      switch provider (anthropic, openai, compat, local, offline)
  /mode <mode>          set approval mode: readonly | ask | auto
  /tools                list available tools
  /usage                show token usage and estimated cost
  /memory ...           show | name <n> | add <fact> | pref <k>=<v> | forget <s>
  /save [title]         save the current session
  /sessions             list saved sessions
  /resume <id>          resume a saved session
  /clear                start a fresh conversation (keeps memory)
  /config               show the resolved configuration
  /mcp                  list connected MCP servers and their tools
  /scope                show the authorised security scope
  /quit                 exit Onyx

Anything that does not start with / is sent to the agent.
"""


def dispatch(app: Any, line: str) -> str:
    parts = line.strip().split(maxsplit=1)
    cmd = parts[0].lower().lstrip("/")
    arg = parts[1].strip() if len(parts) > 1 else ""
    ui = app.ui

    if cmd in ("quit", "exit", "q"):
        return "quit"

    if cmd in ("help", "h", "?"):
        ui.print(HELP)
    elif cmd == "model":
        if not arg:
            ui.info(f"current model: {app.config.model}")
        else:
            app.config.model = arg
            app.rebuild_provider()
            ui.info(f"model is now {arg}")
    elif cmd == "provider":
        if not arg:
            ui.info(f"current provider: {app.config.provider}")
            ui.info("available: " + ", ".join(app.config.providers))
        elif arg not in app.config.providers:
            ui.error(f"unknown provider '{arg}'. Known: {', '.join(app.config.providers)}")
        else:
            app.config.provider = arg
            ok, msg = app.rebuild_provider()
            (ui.info if ok else ui.error)(msg)
    elif cmd == "mode":
        if arg not in MODES:
            ui.error(f"mode must be one of: {', '.join(MODES)}")
        else:
            app.config.mode = arg
            app.approval.mode = arg
            ui.info(f"approval mode is now '{arg}'")
    elif cmd == "tools":
        _show_tools(app)
    elif cmd in ("usage", "cost"):
        ui.print(app.usage.summary())
        for model, slot in app.usage.by_model.items():
            ui.info(f"{model}: {int(slot['input_tokens']):,} in / "
                    f"{int(slot['output_tokens']):,} out · ~${slot['cost']:.4f}")
    elif cmd == "memory":
        _memory(app, arg)
    elif cmd == "save":
        path = app.save_session(title=arg or None)
        ui.info(f"saved session {app.session.id} → {path}")
    elif cmd == "sessions":
        _sessions(app)
    elif cmd == "resume":
        _resume(app, arg)
    elif cmd == "clear":
        app.reset_conversation()
        ui.info("started a fresh conversation")
    elif cmd == "config":
        _config(app)
    elif cmd == "mcp":
        _mcp(app)
    elif cmd == "scope":
        scope = getattr(app, "scope", None)
        if scope is None:
            ui.info("security mode is off (start with --security or --scope)")
        else:
            ui.print(scope.render())
    else:
        ui.error(f"unknown command '/{cmd}'. Type /help.")
    return "continue"


def _show_tools(app: Any) -> None:
    for tool in sorted(app.tools, key=lambda t: t.name):
        tag = " (writes)" if getattr(tool, "writes", False) else ""
        app.ui.info(f"{tool.name}{tag} — {tool.description}")


def _memory(app: Any, arg: str) -> None:
    ui = app.ui
    mem = app.memory
    if not arg or arg == "show":
        rendered = mem.render()
        ui.print(rendered or "(memory is empty)")
        return
    sub, _, rest = arg.partition(" ")
    rest = rest.strip()
    if sub == "name":
        mem.name = rest
        mem.save()
        ui.info(f"will remember your name is {rest}")
    elif sub == "add":
        mem.add_fact(rest)
        mem.save()
        ui.info("remembered")
    elif sub == "forget":
        n = mem.forget(rest)
        mem.save()
        ui.info(f"forgot {n} fact(s)")
    elif sub == "pref":
        key, _, value = rest.partition("=")
        if value:
            mem.set_preference(key.strip(), value.strip())
            mem.save()
            ui.info(f"preference set: {key.strip()} = {value.strip()}")
        else:
            ui.error("usage: /memory pref key=value")
    else:
        ui.error("usage: /memory show | name <n> | add <fact> | pref <k>=<v> | forget <s>")


def _sessions(app: Any) -> None:
    rows = app.store.list()
    if not rows:
        app.ui.info("no saved sessions yet")
        return
    for row in rows[:25]:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(row["updated"]))
        app.ui.info(f"{row['id']}  {when}  {row['messages']:>3} msgs  {row['title']}")


def _resume(app: Any, arg: str) -> None:
    if not arg:
        app.ui.error("usage: /resume <session-id>")
        return
    session = app.store.load(arg)
    if session is None:
        app.ui.error(f"no session matching '{arg}'")
        return
    app.adopt_session(session)
    app.ui.info(f"resumed {session.id} — {len(session.messages)} messages")


def _config(app: Any) -> None:
    c = app.config
    ui = app.ui
    ui.info(f"config file : {c.config_path or '(defaults)'}")
    ui.info(f"provider    : {c.provider} ({c.provider_config().kind})")
    ui.info(f"model       : {c.model}")
    ui.info(f"mode        : {c.mode}")
    ui.info(f"workspace   : {c.workspace_path()}")
    ui.info(f"max steps   : {c.max_iterations}")
    ui.info(f"temperature : {c.temperature}")


def _mcp(app: Any) -> None:
    mgr = getattr(app, "mcp", None)
    if not mgr or not mgr.servers:
        app.ui.info("no MCP servers connected")
        return
    for name, server in mgr.servers.items():
        app.ui.info(f"{name}: {len(server.tools)} tool(s)")
        for spec in server.tools:
            app.ui.info(f"  - {name}.{spec.get('name')}")
