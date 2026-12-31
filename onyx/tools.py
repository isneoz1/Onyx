"""The tool system.

A :class:`Tool` has a name, a human description, a JSON-schema parameter spec
and a ``run`` function. Tools receive a :class:`ToolContext` giving them the
workspace root, the approval policy and a handle to the UI.

All filesystem tools are confined to the workspace root: a path that resolves
outside it is refused before anything happens. Writes and command execution go
through the approval policy.

The built-in set is intentionally small and composable:

    read_file  write_file  edit_file  list_dir  glob  grep  run_command  finish
"""

from __future__ import annotations

import fnmatch
import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .approval import ApprovalPolicy

MAX_READ_BYTES = 400_000
MAX_OUTPUT_CHARS = 30_000


class ToolError(Exception):
    """Raised by a tool to signal a clean, reportable failure."""


@dataclass
class ToolContext:
    workspace: Path
    approval: ApprovalPolicy
    ui: Any = None
    command_timeout: int = 120
    env: dict[str, str] = field(default_factory=dict)

    def resolve(self, path: str) -> Path:
        """Resolve *path* inside the workspace, refusing any escape."""
        if path in ("", ".", "./"):
            return self.workspace
        candidate = (self.workspace / path).resolve() if not os.path.isabs(path) else Path(path).resolve()
        root = self.workspace.resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            raise ToolError(
                f"path '{path}' is outside the workspace ({root}); refused"
            )
        return candidate

    def rel(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.workspace.resolve()))
        except ValueError:
            return str(path)


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    run: Callable[[dict[str, Any], ToolContext], str]
    writes: bool = False

    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def add(self, *tools: Tool) -> None:
        for t in tools:
            self.register(t)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def __iter__(self):
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit]
    return head + f"\n... [truncated, {len(text) - limit} more characters]"


def _str_arg(args: dict, key: str, required: bool = True, default: str = "") -> str:
    val = args.get(key, default)
    if required and (val is None or val == ""):
        raise ToolError(f"missing required argument '{key}'")
    if val is None:
        return default
    return str(val)


# --------------------------------------------------------------------------
# Built-in tools
# --------------------------------------------------------------------------

def _read_file(args: dict, ctx: ToolContext) -> str:
    path = ctx.resolve(_str_arg(args, "path"))
    if not path.exists():
        raise ToolError(f"no such file: {ctx.rel(path)}")
    if path.is_dir():
        raise ToolError(f"{ctx.rel(path)} is a directory; use list_dir")
    data = path.read_bytes()
    if len(data) > MAX_READ_BYTES:
        data = data[:MAX_READ_BYTES]
        truncated = True
    else:
        truncated = False
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    offset = int(args.get("offset", 0) or 0)
    limit = args.get("limit")
    if offset or limit is not None:
        start = max(0, offset)
        end = start + int(limit) if limit is not None else len(lines)
        lines = lines[start:end]
    else:
        start = 0
    numbered = "\n".join(f"{i + start + 1:>6}\t{line}" for i, line in enumerate(lines))
    if truncated:
        numbered += "\n... [file truncated at 400 KB]"
    return numbered or "(empty file)"


def _write_file(args: dict, ctx: ToolContext) -> str:
    rel = _str_arg(args, "path")
    content = _str_arg(args, "content", required=False)
    path = ctx.resolve(rel)
    ok, reason = ctx.approval.allow_write(ctx.rel(path))
    if not ok:
        raise ToolError(f"write refused: {reason}")
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists()
    path.write_text(content, encoding="utf-8")
    verb = "Updated" if existed else "Created"
    return f"{verb} {ctx.rel(path)} ({len(content)} bytes, {content.count(chr(10)) + 1} lines)"


def _edit_file(args: dict, ctx: ToolContext) -> str:
    rel = _str_arg(args, "path")
    old = _str_arg(args, "old_text", required=False)
    new = args.get("new_text", "")
    new = "" if new is None else str(new)
    replace_all = bool(args.get("replace_all", False))
    path = ctx.resolve(rel)
    if not path.exists():
        raise ToolError(f"no such file: {ctx.rel(path)}")
    text = path.read_text(encoding="utf-8", errors="replace")

    if old == "":
        raise ToolError("old_text must not be empty; use write_file to create a file")
    count = text.count(old)
    if count == 0:
        raise ToolError("old_text not found in file; read the file and copy the exact text")
    if count > 1 and not replace_all:
        raise ToolError(
            f"old_text occurs {count} times; pass replace_all=true or add more "
            "surrounding context to make it unique"
        )
    ok, reason = ctx.approval.allow_write(ctx.rel(path))
    if not ok:
        raise ToolError(f"edit refused: {reason}")
    updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    path.write_text(updated, encoding="utf-8")
    n = count if replace_all else 1
    return f"Edited {ctx.rel(path)} ({n} replacement{'s' if n != 1 else ''})"


def _list_dir(args: dict, ctx: ToolContext) -> str:
    rel = args.get("path", ".") or "."
    path = ctx.resolve(str(rel))
    if not path.exists():
        raise ToolError(f"no such directory: {ctx.rel(path)}")
    if not path.is_dir():
        raise ToolError(f"{ctx.rel(path)} is not a directory")
    entries = []
    for child in sorted(path.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
        if child.name in {".git", "__pycache__", ".onyx"}:
            continue
        if child.is_dir():
            entries.append(f"{child.name}/")
        else:
            try:
                size = child.stat().st_size
            except OSError:
                size = 0
            entries.append(f"{child.name}  ({size} B)")
    header = f"{ctx.rel(path) or '.'}:"
    return header + "\n" + ("\n".join(entries) if entries else "(empty)")


def _iter_files(root: Path, skip: set[str]) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for name in filenames:
            out.append(Path(dirpath) / name)
    return out


DEFAULT_SKIP = {".git", "__pycache__", ".onyx", "node_modules", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist", "build"}


def _glob(args: dict, ctx: ToolContext) -> str:
    pattern = _str_arg(args, "pattern")
    root = ctx.resolve(args.get("path", ".") or ".")
    matches: list[str] = []
    for file in _iter_files(root, DEFAULT_SKIP):
        rel = ctx.rel(file)
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(file.name, pattern):
            matches.append(rel)
        if len(matches) >= 500:
            break
    matches.sort()
    if not matches:
        return f"no files match {pattern!r}"
    return f"{len(matches)} match(es):\n" + "\n".join(matches)


def _grep(args: dict, ctx: ToolContext) -> str:
    import re

    pattern = _str_arg(args, "pattern")
    glob_filter = args.get("glob")
    root = ctx.resolve(args.get("path", ".") or ".")
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        raise ToolError(f"invalid regex: {exc}")
    results: list[str] = []
    files = [root] if root.is_file() else _iter_files(root, DEFAULT_SKIP)
    for file in files:
        rel = ctx.rel(file)
        if glob_filter and not (fnmatch.fnmatch(rel, glob_filter) or fnmatch.fnmatch(file.name, glob_filter)):
            continue
        try:
            with file.open("r", encoding="utf-8", errors="ignore") as fh:
                for n, line in enumerate(fh, 1):
                    if rx.search(line):
                        results.append(f"{rel}:{n}: {line.rstrip()[:300]}")
                        if len(results) >= 400:
                            break
        except (OSError, UnicodeDecodeError):
            continue
        if len(results) >= 400:
            break
    if not results:
        return f"no matches for {pattern!r}"
    return f"{len(results)} match(es):\n" + _clip("\n".join(results))


def _run_command(args: dict, ctx: ToolContext) -> str:
    command = _str_arg(args, "command")
    ok, reason = ctx.approval.allow_command(command)
    if not ok:
        raise ToolError(f"command refused: {reason}")
    timeout = int(args.get("timeout", ctx.command_timeout) or ctx.command_timeout)
    env = {**os.environ, **ctx.env}
    is_windows = sys.platform.startswith("win")
    start = time.time()
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(ctx.workspace),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        raise ToolError(f"command timed out after {timeout}s")
    except Exception as exc:  # pragma: no cover - platform dependent
        raise ToolError(f"failed to run command: {exc}")
    dur = time.time() - start
    out = (proc.stdout or "")
    err = (proc.stderr or "")
    body = out
    if err.strip():
        body += ("\n--- stderr ---\n" + err) if body else err
    header = f"[exit {proc.returncode} · {dur:.2f}s]"
    return header + "\n" + _clip(body.strip() or "(no output)")


def _finish(args: dict, ctx: ToolContext) -> str:
    # Sentinel tool: the agent loop treats a call to this as "task complete".
    return _str_arg(args, "summary", required=False, default="Done.")


def builtin_tools() -> ToolRegistry:
    reg = ToolRegistry()
    reg.add(
        Tool(
            name="read_file",
            description="Read a UTF-8 text file from the workspace. Returns numbered lines. Supports optional offset/limit (line based) for large files.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path relative to the workspace root."},
                    "offset": {"type": "integer", "description": "First line to read (0-based)."},
                    "limit": {"type": "integer", "description": "Maximum number of lines to read."},
                },
                "required": ["path"],
            },
            run=_read_file,
        ),
        Tool(
            name="write_file",
            description="Create or overwrite a file with the given content. Requires approval unless running in auto mode.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            run=_write_file,
            writes=True,
        ),
        Tool(
            name="edit_file",
            description="Replace an exact snippet of text in a file. old_text must occur exactly once unless replace_all is true.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_text": {"type": "string", "description": "Exact text to replace."},
                    "new_text": {"type": "string", "description": "Replacement text (empty to delete)."},
                    "replace_all": {"type": "boolean"},
                },
                "required": ["path", "old_text", "new_text"],
            },
            run=_edit_file,
            writes=True,
        ),
        Tool(
            name="list_dir",
            description="List the entries of a directory in the workspace.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Directory path; defaults to the workspace root."}},
            },
            run=_list_dir,
        ),
        Tool(
            name="glob",
            description="Find files whose path or name matches a glob pattern (e.g. **/*.py, src/*.ts).",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "path": {"type": "string", "description": "Root to search from; defaults to the workspace root."},
                },
                "required": ["pattern"],
            },
            run=_glob,
        ),
        Tool(
            name="grep",
            description="Search file contents with a regular expression. Returns file:line: match. Optional glob filter.",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "A Python regular expression."},
                    "path": {"type": "string"},
                    "glob": {"type": "string", "description": "Only search files matching this glob."},
                },
                "required": ["pattern"],
            },
            run=_grep,
        ),
        Tool(
            name="run_command",
            description="Run a shell command in the workspace and return its output. Requires approval; destructive commands are always confirmed.",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "timeout": {"type": "integer", "description": "Seconds before the command is killed."},
                },
                "required": ["command"],
            },
            run=_run_command,
            writes=True,
        ),
        Tool(
            name="finish",
            description="Call this when the task is fully complete to end the turn, with a short summary of what changed.",
            parameters={
                "type": "object",
                "properties": {"summary": {"type": "string"}},
            },
            run=_finish,
        ),
    )
    return reg
