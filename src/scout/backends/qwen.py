"""Qwen backend stub. Will be implemented in the cross-backbone phase (M-cross)."""

from __future__ import annotations

from scout.backends.base import CompletionResult, Message


class QwenBackend:
    name = "qwen"

    async def complete(
        self,
        messages: list[Message],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> CompletionResult:
        raise NotImplementedError("phase M-cross")
