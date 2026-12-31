"""The agent loop.

One *turn* is: take the operator's message, then repeatedly ask the model what
to do. When the model asks for tool calls, run them (through the approval
policy), feed the results back, and ask again — until the model answers with
plain text or calls ``finish``, or a safety limit is hit.

The loop is provider-agnostic: it consumes the event stream defined in
:mod:`onyx.providers` and never talks to a network or a terminal directly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from . import effort as _effort
from . import messages as M
from .compact import build_summary_prompt, compact
from .config import Config
from .providers import (
    ErrorEvent,
    Provider,
    ProviderError,
    TextDelta,
    ToolCallEvent,
    UsageEvent,
)
from .tools import ToolContext, ToolError, ToolRegistry
from .ui import BaseUI
from .usage import UsageTracker


@dataclass
class TurnResult:
    text: str = ""
    iterations: int = 0
    tool_calls: int = 0
    stopped: str = "done"  # done | max_iterations | error | interrupted
    error: str = ""


class Agent:
    def __init__(
        self,
        provider: Provider,
        tools: ToolRegistry,
        config: Config,
        ui: BaseUI,
        ctx: ToolContext,
        usage: UsageTracker | None = None,
        system_extra: str = "",
    ):
        self.provider = provider
        self.tools = tools
        self.config = config
        self.ui = ui
        self.ctx = ctx
        self.usage = usage or UsageTracker(pricing=config.pricing)
        self.messages: list[dict] = []
        self._system_extra = system_extra
        self._ensure_system()

    # -- setup -------------------------------------------------------------
    def _ensure_system(self) -> None:
        if self.messages and self.messages[0]["role"] == "system":
            return
        prompt = self.config.system_prompt
        if self._system_extra:
            prompt = prompt + "\n\n" + self._system_extra
        prompt += (
            f"\n\nWorkspace: {self.config.workspace_path()}"
            f"\nApproval mode: {self.config.mode}"
            "\nYou have tools to read, write and edit files, list directories, "
            "glob, grep and run shell commands. Use them. Call finish when done."
        )
        self.messages.insert(0, M.system(prompt))

    def load_history(self, history: list[dict]) -> None:
        """Replace the conversation (e.g. when resuming a session)."""
        self.messages = list(history)
        if not self.messages or self.messages[0]["role"] != "system":
            self._ensure_system()

    def set_provider(self, provider: Provider) -> None:
        self.provider = provider

    # -- the loop ----------------------------------------------------------
    def run_turn(self, user_input: str) -> TurnResult:
        self.messages.append(M.user(user_input))
        self._maybe_compact()
        result = TurnResult()
        tool_schemas = self.tools.schemas()

        for iteration in range(1, self.config.max_iterations + 1):
            result.iterations = iteration
            try:
                assistant_msg, calls = self._one_exchange(tool_schemas)
            except ProviderError as exc:
                self.ui.error(f"provider error: {exc}")
                result.stopped = "error"
                result.error = str(exc)
                return result
            except KeyboardInterrupt:
                self.ui.warn("interrupted")
                result.stopped = "interrupted"
                return result

            self.messages.append(assistant_msg)
            result.text = M.text_of(assistant_msg)

            if not calls:
                result.stopped = "done"
                return result

            finished = False
            for call in calls:
                result.tool_calls += 1
                if call.name == "finish":
                    summary = str(call.arguments.get("summary", "")).strip()
                    if summary:
                        result.text = summary
                    # Record a tool result so the transcript stays well-formed.
                    self.messages.append(M.tool_result(call, summary or "Done."))
                    finished = True
                    continue
                output, ok = self._execute(call)
                self.messages.append(M.tool_result(call, output, ok=ok))

            if finished:
                result.stopped = "done"
                return result

        self.ui.warn(f"reached the {self.config.max_iterations}-step limit")
        result.stopped = "max_iterations"
        return result

    def _one_exchange(self, tool_schemas: list[dict]) -> tuple[dict, list]:
        """One request to the model; returns (assistant_message, tool_calls)."""
        text_parts: list[str] = []
        calls: list = []
        started = False
        in_tok = out_tok = 0

        kind = self.config.provider_config().kind
        level = self.config.effort
        if kind == "anthropic":
            extra = _effort.anthropic_params(level)
        elif kind in ("openai", "openai-compatible"):
            extra = _effort.openai_params(level, self.config.model)
        else:
            extra = {}
        max_toks = _effort.scaled_max_tokens(level, self.config.max_tokens)

        for event in self.provider.stream(
            self.messages,
            tool_schemas,
            temperature=self.config.temperature,
            max_tokens=max_toks,
            extra_params=extra or None,
        ):
            if isinstance(event, TextDelta):
                if not started:
                    self.ui.assistant_start()
                    started = True
                text_parts.append(event.text)
                self.ui.assistant_text(event.text)
            elif isinstance(event, ToolCallEvent):
                calls.append(event.call)
            elif isinstance(event, UsageEvent):
                in_tok += event.input_tokens
                out_tok += event.output_tokens
            elif isinstance(event, ErrorEvent):
                raise ProviderError(event.message)

        if started:
            self.ui.assistant_end("".join(text_parts))
        self.usage.add(self.config.model, in_tok, out_tok)
        self._emit_status()

        assistant_msg = M.assistant("".join(text_parts), calls)
        if calls:
            for call in calls:
                self.ui.tool_call(call.name, call.arguments)
        return assistant_msg, calls

    def _execute(self, call) -> tuple[str, bool]:
        tool = self.tools.get(call.name)
        if tool is None:
            msg = f"unknown tool: {call.name}"
            self.ui.tool_result(call.name, msg, ok=False)
            return msg, False
        try:
            output = tool.run(call.arguments, self.ctx)
            self.ui.tool_result(call.name, output, ok=True)
            return output, True
        except ToolError as exc:
            self.ui.tool_result(call.name, str(exc), ok=False)
            return f"Error: {exc}", False
        except Exception as exc:  # pragma: no cover - defensive
            detail = f"unexpected error: {type(exc).__name__}: {exc}"
            self.ui.tool_result(call.name, detail, ok=False)
            return f"Error: {detail}", False

    def _maybe_compact(self) -> None:
        if not getattr(self.config, "auto_compact", False):
            return
        new_messages, did = compact(
            self.messages, self._summarize, budget=self.config.context_budget
        )
        if did:
            self.messages = new_messages
            self.ui.info("compacted earlier context to stay within budget")

    def _summarize(self, msgs: list[dict]) -> str:
        try:
            parts: list[str] = []
            for event in self.provider.stream(
                build_summary_prompt(msgs), None, temperature=0.0, max_tokens=512
            ):
                if isinstance(event, TextDelta):
                    parts.append(event.text)
            return "".join(parts)
        except Exception:
            # Fall back to a trivial, deterministic summary rather than fail.
            return f"{len(msgs)} earlier messages (summary unavailable)."

    def _emit_status(self) -> None:
        self.ui.status({
            "provider": self.config.provider,
            "model": self.config.model,
            "mode": self.config.mode,
            "tokens": self.usage.total_tokens,
            "cost": self.usage.cost,
        })
