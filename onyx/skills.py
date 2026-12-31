"""Skills — reusable, named instruction bundles.

A *skill* is a Markdown file with a little frontmatter:

    ---
    name: review-pr
    description: Checklist for reviewing a pull request.
    ---
    When reviewing, check: tests, error handling, naming, ...

Skills are discovered from ``<workspace>/.onyx/skills`` and ``~/.onyx/skills``.
Onyx uses *progressive disclosure*: the model is told each skill's name and
one-line description up front, and loads a skill's full body only when it calls
the ``use_skill`` tool. This keeps the context small until a skill is needed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .memory import onyx_home
from .tools import Tool, ToolContext, ToolError


@dataclass
class Skill:
    name: str
    description: str
    path: Path
    body: str = ""


def _parse(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8", errors="replace")
    name = path.stem
    description = ""
    body = text
    if text.lstrip().startswith("---"):
        stripped = text.lstrip()
        end = stripped.find("---", 3)
        if end != -1:
            front = stripped[3:end]
            body = stripped[end + 3:].lstrip("\n")
            for line in front.splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    key = key.strip().lower()
                    value = value.strip()
                    if key == "name" and value:
                        name = value
                    elif key == "description" and value:
                        description = value
    if not description:
        # first non-empty, non-heading line
        for line in body.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                description = line[:120]
                break
    return Skill(name=name, description=description, path=path, body=body.strip())


class SkillStore:
    def __init__(self, workspace: Path | None = None):
        self.dirs: list[Path] = []
        if workspace is not None:
            self.dirs.append(Path(workspace) / ".onyx" / "skills")
        self.dirs.append(onyx_home() / "skills")

    def discover(self) -> list[Skill]:
        found: dict[str, Skill] = {}
        for d in self.dirs:
            if not d.is_dir():
                continue
            for path in sorted(d.glob("*.md")):
                try:
                    skill = _parse(path)
                except OSError:
                    continue
                found.setdefault(skill.name, skill)
        return list(found.values())

    def get(self, name: str) -> Skill | None:
        name = name.strip().lower()
        for skill in self.discover():
            if skill.name.lower() == name:
                return skill
        return None

    def render_catalog(self) -> str:
        skills = self.discover()
        if not skills:
            return ""
        lines = ["Available skills (call use_skill with the name to load one):"]
        for s in skills:
            lines.append(f"- {s.name}: {s.description}")
        return "\n".join(lines)


def build_skill_tools(store: SkillStore) -> list[Tool]:
    def _use_skill(args: dict, ctx: ToolContext) -> str:
        name = str(args.get("name", "")).strip()
        if not name:
            raise ToolError("provide the skill name")
        skill = store.get(name)
        if skill is None:
            available = ", ".join(s.name for s in store.discover()) or "(none)"
            raise ToolError(f"no skill '{name}'. Available: {available}")
        return f"# Skill: {skill.name}\n{skill.body}"

    def _list_skills(args: dict, ctx: ToolContext) -> str:
        cat = store.render_catalog()
        return cat or "no skills found (add .md files under .onyx/skills/)"

    return [
        Tool("list_skills", "List the reusable skills available to load.",
             {"type": "object", "properties": {}}, _list_skills),
        Tool("use_skill", "Load a named skill's full instructions into the conversation.",
             {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
             _use_skill),
    ]
