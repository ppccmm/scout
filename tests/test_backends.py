"""Backend tests: pure logic only. Live tests are marked @pytest.mark.live."""

from __future__ import annotations

import pytest

from scout.backends import get_backend
from scout.backends.anthropic import AnthropicBackend
from scout.backends.base import CompletionResult, LLMBackend, Message
from scout.backends.deepseek import DeepSeekBackend
from scout.backends.openai_compat import OpenAIBackend
from scout.backends.qwen import QwenBackend


def test_get_backend_deepseek():
    b = get_backend("deepseek-v3")
    assert isinstance(b, DeepSeekBackend)
    assert b.name == "deepseek-v3"


def test_get_backend_claude():
    b = get_backend("claude-3-5-sonnet")
    assert isinstance(b, AnthropicBackend)


def test_get_backend_openai():
    b = get_backend("gpt-4o")
    assert isinstance(b, OpenAIBackend)


def test_get_backend_unknown():
    with pytest.raises(ValueError, match="Unknown backend"):
        get_backend("nonexistent-model")


def test_backend_protocol():
    b = get_backend("deepseek-v3")
    assert isinstance(b, LLMBackend)


def test_completion_result_fields():
    r = CompletionResult(text="hello", tokens_in=10, tokens_out=5, latency_ms=100.0)
    assert r.text == "hello"
    assert r.tokens_in == 10
    assert r.tokens_out == 5
    assert r.latency_ms == 100.0
    assert r.raw_response_id == ""


def test_qwen_raises_not_implemented():
    import asyncio

    b = QwenBackend()
    with pytest.raises(NotImplementedError):
        asyncio.run(b.complete([Message(role="user", content="hi")]))


@pytest.mark.live
async def test_deepseek_health_check():
    backend = DeepSeekBackend()
    result = await backend.complete(
        [Message(role="user", content="Say OK and nothing else.")],
        temperature=0,
        max_tokens=16,
    )
    assert "ok" in result.text.lower() or result.text.strip()
    assert result.tokens_in > 0


@pytest.mark.live
async def test_anthropic_health_check():
    backend = AnthropicBackend()
    result = await backend.complete(
        [Message(role="user", content="Say OK and nothing else.")],
        temperature=0,
        max_tokens=16,
    )
    assert result.tokens_in > 0


@pytest.mark.live
async def test_openai_health_check():
    backend = OpenAIBackend()
    result = await backend.complete(
        [Message(role="user", content="Say OK and nothing else.")],
        temperature=0,
        max_tokens=16,
    )
    assert result.tokens_in > 0
