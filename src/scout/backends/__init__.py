"""LLM backend factory and exports."""

from __future__ import annotations

from scout.backends.base import CompletionResult, LLMBackend, Message


def get_backend(name: str) -> LLMBackend:
    """Return the backend instance for the given name."""
    if name in ("deepseek-v3", "deepseek"):
        from scout.backends.deepseek import DeepSeekBackend

        return DeepSeekBackend()
    if name in ("claude-3-5-sonnet", "claude", "anthropic"):
        from scout.backends.anthropic import AnthropicBackend

        return AnthropicBackend()
    if name in ("gpt-4o", "openai"):
        from scout.backends.openai_compat import OpenAIBackend

        return OpenAIBackend()
    if name in ("qwen",):
        from scout.backends.qwen import QwenBackend

        return QwenBackend()
    raise ValueError(
        f"Unknown backend: {name!r}. Choose from: deepseek-v3, claude-3-5-sonnet, gpt-4o, qwen"
    )


__all__ = ["get_backend", "LLMBackend", "CompletionResult", "Message"]
