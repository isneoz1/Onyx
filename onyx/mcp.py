"""A small, correct MCP (Model Context Protocol) client over stdio.

Onyx can launch MCP servers declared in ``onyx.toml`` and expose their tools to
the model as ordinary Onyx tools (prefixed with the server name). Only the
stdio transport and the ``initialize`` / ``tools/list`` / ``tools/call``
methods are implemented — enough to use the great majority of MCP servers.

Configuration::

    [mcp_servers.filesystem]
    command = "npx"
    args = ["-y", "@modelcontextprotocol/server-filesystem", "."]

Tool results are returned as text; non-text content blocks are summarised.
"""

from __future__ import annotations

import json
import subprocess
import threading
from dataclasses import dataclass, field
from typing import Any

from .tools import Tool, ToolContext, ToolError

PROTOCOL_VERSION = "2024-11-05"


class MCPError(Exception):
    pass


@dataclass
class MCPServer:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None

    _proc: subprocess.Popen | None = field(default=None, repr=False)
    _id: int = 0
    _lock: Any = field(default_factory=threading.Lock, repr=False)
    tools: list[dict] = field(default_factory=list)

    # -- lifecycle ---------------------------------------------------------
    def start(self, timeout: float = 30.0) -> None:
        import os

        full_env = {**os.environ, **self.env}
        try:
            self._proc = subprocess.Popen(
                [self.command, *self.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=full_env,
                cwd=self.cwd,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
        except FileNotFoundError:
            raise MCPError(f"command not found: {self.command}")
        self._initialize(timeout)
        self.tools = self._list_tools(timeout)

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None

    # -- JSON-RPC ----------------------------------------------------------
    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def _send(self, method: str, params: dict | None = None, *, notify: bool = False) -> int | None:
        if not self._proc or self._proc.stdin is None:
            raise MCPError("server not running")
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        rid = None
        if not notify:
            rid = self._next_id()
            msg["id"] = rid
        self._proc.stdin.write(json.dumps(msg) + "\n")
        self._proc.stdin.flush()
        return rid

    def _read_result(self, rid: int, timeout: float) -> dict:
        if not self._proc or self._proc.stdout is None:
            raise MCPError("server not running")
        # stdio servers answer in order; read lines until our id appears.
        while True:
            line = self._proc.stdout.readline()
            if line == "":
                raise MCPError("server closed the connection")
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            if data.get("id") == rid:
                if "error" in data:
                    raise MCPError(str(data["error"].get("message", data["error"])))
                return data.get("result", {})
            # otherwise it's a notification/log; ignore.

    def _request(self, method: str, params: dict | None, timeout: float) -> dict:
        with self._lock:
            rid = self._send(method, params)
            return self._read_result(rid, timeout)  # type: ignore[arg-type]

    def _initialize(self, timeout: float) -> None:
        self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "Onyx", "version": "1.0.0"},
            },
            timeout,
        )
        self._send("notifications/initialized", {}, notify=True)

    def _list_tools(self, timeout: float) -> list[dict]:
        result = self._request("tools/list", {}, timeout)
        return result.get("tools", [])

    def call(self, tool_name: str, arguments: dict, timeout: float = 120.0) -> str:
        result = self._request("tools/call", {"name": tool_name, "arguments": arguments}, timeout)
        return _render_content(result.get("content", []), result.get("isError", False))


def _render_content(content: list, is_error: bool) -> str:
    parts: list[str] = []
    for block in content or []:
        if not isinstance(block, dict):
            parts.append(str(block))
            continue
        btype = block.get("type")
        if btype == "text":
            parts.append(block.get("text", ""))
        elif btype == "image":
            parts.append("[image content omitted]")
        elif btype == "resource":
            res = block.get("resource", {})
            parts.append(res.get("text") or f"[resource {res.get('uri', '')}]")
        else:
            parts.append(json.dumps(block)[:500])
    text = "\n".join(p for p in parts if p) or "(no content)"
    if is_error:
        raise ToolError(text)
    return text


def wrap_server_tools(server: MCPServer) -> list[Tool]:
    """Turn an MCP server's advertised tools into Onyx tools."""
    tools: list[Tool] = []
    for spec in server.tools:
        tname = spec.get("name", "")
        if not tname:
            continue
        qualified = f"{server.name}.{tname}"

        def _make(server=server, tname=tname):
            def _run(args: dict, ctx: ToolContext) -> str:
                return server.call(tname, args)
            return _run

        tools.append(
            Tool(
                name=qualified,
                description=f"[{server.name}] {spec.get('description', '')}",
                parameters=spec.get("inputSchema") or {"type": "object", "properties": {}},
                run=_make(),
                writes=True,  # treat external tools as potentially side-effecting
            )
        )
    return tools


class MCPManager:
    def __init__(self) -> None:
        self.servers: dict[str, MCPServer] = {}

    def start_all(self, configs: dict[str, dict], ui=None) -> list[Tool]:
        tools: list[Tool] = []
        for name, cfg in configs.items():
            command = cfg.get("command")
            if not command:
                continue
            server = MCPServer(
                name=name,
                command=command,
                args=[str(a) for a in cfg.get("args", [])],
                env={str(k): str(v) for k, v in (cfg.get("env") or {}).items()},
                cwd=cfg.get("cwd"),
            )
            try:
                server.start()
            except MCPError as exc:
                if ui:
                    ui.warn(f"MCP '{name}' failed to start: {exc}")
                continue
            self.servers[name] = server
            server_tools = wrap_server_tools(server)
            tools.extend(server_tools)
            if ui:
                ui.info(f"MCP '{name}' connected — {len(server_tools)} tool(s)")
        return tools

    def stop_all(self) -> None:
        for server in self.servers.values():
            server.stop()
        self.servers.clear()
