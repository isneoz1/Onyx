from __future__ import annotations

import textwrap

from onyx.config import Config, DEFAULT_SYSTEM_PROMPT


def test_defaults_are_offline_and_safe():
    c = Config()
    assert c.provider == "offline"
    assert c.mode == "ask"
    assert "offline" in c.providers


def test_overrides_apply():
    c = Config.load(overrides={"provider": "openai", "model": "gpt-4o", "mode": "auto"})
    assert c.provider == "openai"
    assert c.model == "gpt-4o"
    assert c.mode == "auto"


def test_invalid_mode_falls_back_to_ask():
    c = Config.load(overrides={"mode": "yolo"})
    assert c.mode == "ask"


def test_toml_file_is_read(tmp_path):
    cfg = tmp_path / "onyx.toml"
    cfg.write_text(textwrap.dedent("""
        provider = "compat"
        model = "my-model"
        mode = "auto"
        max_iterations = 7

        [providers.compat]
        kind = "openai-compatible"
        base_url = "http://localhost:1234/v1"
        api_key = "sk-test"

        [pricing]
        "my-model" = [1.0, 2.0]

        [mcp_servers.fs]
        command = "echo"
        args = ["hi"]
    """), encoding="utf-8")
    c = Config.load(path=cfg)
    assert c.provider == "compat"
    assert c.model == "my-model"
    assert c.max_iterations == 7
    assert c.providers["compat"].base_url == "http://localhost:1234/v1"
    assert c.providers["compat"].resolve_key() == "sk-test"
    assert c.pricing["my-model"] == (1.0, 2.0)
    assert c.mcp_servers["fs"]["command"] == "echo"


def test_api_key_from_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-123")
    c = Config()
    assert c.providers["anthropic"].resolve_key() == "sk-ant-123"


def test_system_prompt_present():
    assert "Onyx" in DEFAULT_SYSTEM_PROMPT
    assert "NeoZ" in DEFAULT_SYSTEM_PROMPT
