from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make the package importable when tests run from the repo root.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from onyx.approval import ApprovalPolicy  # noqa: E402
from onyx.config import Config  # noqa: E402
from onyx.tools import ToolContext, builtin_tools  # noqa: E402
from onyx.ui import BaseUI  # noqa: E402


@pytest.fixture
def workspace(tmp_path) -> Path:
    (tmp_path / "hello.txt").write_text("hello world\nsecond line\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "mod.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def auto_ctx(workspace) -> ToolContext:
    policy = ApprovalPolicy(mode="auto")
    return ToolContext(workspace=workspace, approval=policy, ui=BaseUI())


@pytest.fixture
def config(workspace) -> Config:
    return Config.load(overrides={"workspace": str(workspace), "provider": "offline", "mode": "auto"})


@pytest.fixture
def tools():
    return builtin_tools()


@pytest.fixture
def silent_ui() -> BaseUI:
    return BaseUI()
