from __future__ import annotations

import pytest

from onyx.approval import ApprovalPolicy
from onyx.skills import SkillStore, build_skill_tools
from onyx.tools import ToolContext, ToolError
from onyx.ui import BaseUI


@pytest.fixture
def skilled_ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ONYX_HOME", str(tmp_path / "home"))
    skills = tmp_path / ".onyx" / "skills"
    skills.mkdir(parents=True)
    (skills / "review.md").write_text(
        "---\nname: review\ndescription: Review checklist.\n---\nCheck tests and errors.\n",
        encoding="utf-8",
    )
    (skills / "deploy.md").write_text("# Deploy\nRun the deploy steps carefully.\n", encoding="utf-8")
    return tmp_path


def test_discover_and_parse(skilled_ws):
    store = SkillStore(skilled_ws)
    skills = {s.name: s for s in store.discover()}
    assert "review" in skills
    assert skills["review"].description == "Review checklist."
    # deploy has no frontmatter -> description from first non-heading line
    assert "deploy" in skills
    assert "deploy steps" in skills["deploy"].description.lower()


def test_catalog_lists_names(skilled_ws):
    store = SkillStore(skilled_ws)
    cat = store.render_catalog()
    assert "review" in cat and "deploy" in cat


def test_use_skill_tool_returns_body(skilled_ws):
    store = SkillStore(skilled_ws)
    tools = {t.name: t for t in build_skill_tools(store)}
    ctx = ToolContext(workspace=skilled_ws, approval=ApprovalPolicy(mode="auto"), ui=BaseUI())
    out = tools["use_skill"].run({"name": "review"}, ctx)
    assert "Check tests and errors" in out


def test_use_unknown_skill_errors(skilled_ws):
    store = SkillStore(skilled_ws)
    tools = {t.name: t for t in build_skill_tools(store)}
    ctx = ToolContext(workspace=skilled_ws, approval=ApprovalPolicy(mode="auto"), ui=BaseUI())
    with pytest.raises(ToolError):
        tools["use_skill"].run({"name": "ghost"}, ctx)
