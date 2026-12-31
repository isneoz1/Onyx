from __future__ import annotations

from onyx.messages import assistant, system, tool_result, user
from onyx.messages import ToolCall
from onyx.providers import GeminiProvider


def test_translate_system_and_roles():
    msgs = [system("be onyx"), user("hi"), assistant("hello")]
    system_text, contents = GeminiProvider._translate(msgs)
    assert system_text == "be onyx"
    assert contents[0] == {"role": "user", "parts": [{"text": "hi"}]}
    assert contents[1]["role"] == "model"


def test_translate_tool_call_and_result():
    msgs = [
        assistant("", [ToolCall("c1", "read_file", {"path": "a"})]),
        tool_result(ToolCall("c1", "read_file", {}), "data", ok=True),
    ]
    _, contents = GeminiProvider._translate(msgs)
    call = contents[0]
    assert call["role"] == "model"
    assert call["parts"][0]["functionCall"]["name"] == "read_file"
    result = contents[1]
    assert result["role"] == "user"
    assert result["parts"][0]["functionResponse"]["name"] == "read_file"
    assert result["parts"][0]["functionResponse"]["response"]["content"] == "data"


def test_build_provider_requires_key(monkeypatch):
    from onyx.config import Config
    from onyx.providers import ProviderError, build_provider

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    cfg = Config.load(overrides={"provider": "gemini", "model": "gemini-2.0-flash"})
    try:
        build_provider(cfg)
    except ProviderError as exc:
        assert "Gemini" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ProviderError without a key")
