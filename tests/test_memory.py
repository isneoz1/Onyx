from __future__ import annotations

from onyx.memory import Memory


def test_add_and_render(tmp_path):
    path = tmp_path / "memory.json"
    mem = Memory(path=path)
    mem.name = "NeoZ"
    mem.add_fact("prefers concise answers")
    mem.set_preference("language", "French")
    mem.save()

    reloaded = Memory.load(path)
    assert reloaded.name == "NeoZ"
    assert "prefers concise answers" in reloaded.facts
    assert reloaded.preferences["language"] == "French"
    rendered = reloaded.render()
    assert "NeoZ" in rendered
    assert "French" in rendered


def test_forget(tmp_path):
    mem = Memory(path=tmp_path / "m.json")
    mem.add_fact("likes tea")
    mem.add_fact("likes coffee")
    removed = mem.forget("tea")
    assert removed == 1
    assert mem.facts == ["likes coffee"]


def test_empty_memory_renders_blank(tmp_path):
    mem = Memory(path=tmp_path / "m.json")
    assert mem.is_empty()
    assert mem.render() == ""


def test_dedupe_facts(tmp_path):
    mem = Memory(path=tmp_path / "m.json")
    mem.add_fact("same")
    mem.add_fact("same")
    assert mem.facts == ["same"]
