"""Command-line entry point and the interactive REPL.

``onyx``                      start the interactive shell
``onyx -p "fix the build"``   run one task non-interactively, then exit
``onyx --provider anthropic --model claude-opus-4-8``
``onyx --resume <id>`` / ``--continue``
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import APP_NAME, REPO, __version__
from .agent import Agent
from .approval import ApprovalPolicy
from .commands import dispatch
from .config import Config, MODES
from .memory import Memory
from .providers import ProviderError, build_provider
from .session import Session, SessionStore
from .security.scope import load_scope
from .security.tools import build_security_tools
from .tools import ToolContext, builtin_tools
from .ui import make_ui
from .usage import UsageTracker

SECURITY_SYSTEM_EXTRA = """\
Security mode is ON. You may assist with authorised, ethical security work only.
- You have sec_* tools: static code review, secret scanning, dependency audit, \
report writing, and (when an authorised scope is defined) benign network \
reconnaissance (HTTP security headers, TLS facts, DNS, bounded port checks).
- Never act against a target that is not inside the declared authorised scope; \
the tools enforce this and will refuse, and so must you.
- Do not help with exploitation, credential attacks, phishing, social \
engineering, evasion of detection, or any unscoped or mass activity. If asked, \
decline and steer toward defensive or properly-authorised, scoped testing.
- Always remind the operator that they must have written permission to test a \
system they do not own."""


class App:
    def __init__(self, config: Config, ui, *, assume_yes: bool = False):
        self.config = config
        self.ui = ui
        self.usage = UsageTracker(pricing=config.pricing)
        self.memory = Memory.load()
        self.tools = builtin_tools()
        self.mcp = None

        self.approval = ApprovalPolicy(
            mode=config.mode,
            confirm=(None if ui.quiet else ui.confirm),
            assume_yes=assume_yes,
        )
        self.ctx = ToolContext(
            workspace=config.workspace_path(),
            approval=self.approval,
            ui=ui,
            command_timeout=config.command_timeout,
        )

        # Security toolkit (ethical, authorised, scoped).
        self.scope = load_scope(
            in_scope=config.in_scope,
            out_of_scope=config.out_of_scope,
            scope_file=config.scope_file or None,
        )
        security_extra = ""
        if config.security_enabled:
            for tool in build_security_tools(self.scope):
                self.tools.register(tool)
            security_extra = "\n\n" + SECURITY_SYSTEM_EXTRA
            if self.scope.is_empty():
                ui.info("security mode on · static analysis only (no scope defined)")
            else:
                ui.info(f"security mode on · {len(self.scope.in_scope)} authorised target(s)")

        self._start_mcp()

        try:
            provider = build_provider(config)
        except ProviderError as exc:
            ui.warn(f"{exc}")
            ui.warn("falling back to the offline provider; use /provider to switch.")
            config.provider = "offline"
            provider = build_provider(config)

        self.agent = Agent(
            provider=provider,
            tools=self.tools,
            config=config,
            ui=ui,
            ctx=self.ctx,
            usage=self.usage,
            system_extra=self.memory.render() + security_extra,
        )
        self.store = SessionStore(config.workspace_path())
        self.session = Session(
            model=config.model, provider=config.provider,
            workspace=str(config.workspace_path()),
        )

    # -- MCP ---------------------------------------------------------------
    def _start_mcp(self) -> None:
        if not self.config.mcp_servers:
            return
        try:
            from .mcp import MCPManager
        except Exception:  # pragma: no cover
            return
        self.mcp = MCPManager()
        extra = self.mcp.start_all(self.config.mcp_servers, ui=self.ui)
        for tool in extra:
            self.tools.register(tool)

    # -- provider / session management ------------------------------------
    def rebuild_provider(self) -> tuple[bool, str]:
        try:
            provider = build_provider(self.config)
        except ProviderError as exc:
            return False, str(exc)
        self.agent.set_provider(provider)
        self.session.provider = self.config.provider
        self.session.model = self.config.model
        return True, f"provider is now {self.config.provider}:{self.config.model}"

    def save_session(self, title: str | None = None) -> Path:
        if title:
            self.session.title = title
        self.session.messages = self.agent.messages
        self.session.model = self.config.model
        self.session.provider = self.config.provider
        return self.store.save(self.session)

    def adopt_session(self, session: Session) -> None:
        self.session = session
        self.agent.load_history(session.messages)
        if session.model:
            self.config.model = session.model
        if session.provider and session.provider in self.config.providers:
            self.config.provider = session.provider
            self.rebuild_provider()

    def reset_conversation(self) -> None:
        self.agent.messages = []
        self.agent._ensure_system()
        self.session = Session(
            model=self.config.model, provider=self.config.provider,
            workspace=str(self.config.workspace_path()),
        )

    # -- running -----------------------------------------------------------
    def run_once(self, prompt: str) -> int:
        result = self.agent.run_turn(prompt)
        if not self.ui.quiet:
            self.ui.rule(result.stopped)
        else:
            # quiet one-shot: print only the final answer to stdout
            sys.stdout.write((result.text or "").rstrip() + "\n")
        return 0 if result.stopped in ("done",) else 1

    def repl(self) -> int:
        ui = self.ui
        ui.banner()
        ui.info(f"workspace: {self.config.workspace_path()}")
        ui.info(f"provider : {self.config.provider}:{self.config.model}  ·  mode: {self.config.mode}")
        ui.info("type /help for commands, /quit to exit")
        ui.rule()
        while True:
            try:
                line = input("\nonyx › ").strip()
            except (EOFError, KeyboardInterrupt):
                ui.print()
                break
            if not line:
                continue
            if line.startswith("/"):
                if dispatch(self, line) == "quit":
                    break
                continue
            ui.user_echo(line)
            try:
                self.agent.run_turn(line)
            except KeyboardInterrupt:
                ui.warn("interrupted — back to the prompt")
            # auto-save after each turn so work is never lost
            try:
                self.save_session()
            except OSError:
                pass
        self.shutdown()
        return 0

    def shutdown(self) -> None:
        if self.mcp:
            self.mcp.stop_all()
        if self.usage.requests:
            self.ui.info(self.usage.summary())


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="onyx",
        description=f"{APP_NAME} — an autonomous terminal coding agent. Created by NeoZ. {REPO}",
    )
    p.add_argument("prompt", nargs="*", help="a task to run, then exit (same as -p)")
    p.add_argument("-p", "--print", dest="print_prompt", metavar="TASK",
                   help="run one task non-interactively and print the result")
    p.add_argument("--provider", help="provider to use (anthropic, openai, compat, local, offline)")
    p.add_argument("--model", help="model name")
    p.add_argument("--mode", choices=MODES, help="approval mode")
    p.add_argument("-w", "--workspace", help="project directory to work in (default: cwd)")
    p.add_argument("-c", "--config", help="path to an onyx.toml config file")
    p.add_argument("--security", action="store_true",
                   help="enable the ethical-security toolkit (sec_* tools)")
    p.add_argument("--scope", metavar="FILE",
                   help="path to an authorised-scope file (enables scoped network recon)")
    p.add_argument("--continue", dest="continue_last", action="store_true",
                   help="resume the most recent session")
    p.add_argument("--resume", metavar="ID", help="resume a session by id")
    p.add_argument("--yes", action="store_true", help="auto-confirm approvals in non-interactive runs")
    p.add_argument("--plain", action="store_true", help="disable rich formatting")
    p.add_argument("--version", action="version", version=f"{APP_NAME} {__version__} (created by NeoZ)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    overrides: dict = {}
    if args.provider:
        overrides["provider"] = args.provider
    if args.model:
        overrides["model"] = args.model
    if args.mode:
        overrides["mode"] = args.mode
    if args.workspace:
        overrides["workspace"] = args.workspace
    if args.security:
        overrides["security_enabled"] = True
    if args.scope:
        overrides["security_enabled"] = True
        overrides["scope_file"] = args.scope

    config = Config.load(path=args.config, overrides=overrides)

    oneshot_prompt = args.print_prompt or (" ".join(args.prompt) if args.prompt else "")
    quiet = bool(args.print_prompt)  # -p is the quiet, scriptable form
    ui = make_ui(plain=args.plain, quiet=quiet)

    app = App(config, ui, assume_yes=args.yes or quiet)

    if args.resume:
        session = app.store.load(args.resume)
        if session:
            app.adopt_session(session)
            ui.info(f"resumed session {session.id}")
        else:
            ui.error(f"no session matching '{args.resume}'")
    elif args.continue_last:
        session = app.store.latest()
        if session:
            app.adopt_session(session)
            ui.info(f"resumed latest session {session.id}")
        else:
            ui.warn("no previous session to continue")

    try:
        if oneshot_prompt:
            return app.run_once(oneshot_prompt)
        return app.repl()
    finally:
        if oneshot_prompt:
            app.shutdown()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
