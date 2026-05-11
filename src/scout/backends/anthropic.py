"""Anthropic Claude backend using the official SDK."""

from __future__ import annotations

import os
import time

import anthropic as _anthropic

from scout.backends.base import CompletionResult, Message

DEFAULT_MODEL = "claude-3-5-sonnet-latest"


class AnthropicBackend:
    name = "claude-3-5-sonnet"

    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None) -> None:
        self.model = model
        self._client = _anthropic.AsyncAnthropic(
            api_key=api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        )

    async def complete(
        self,
        messages: list[Message],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> CompletionResult:
        system_parts = [m.content for m in messages if m.role == "system"]
        non_system = [m for m in messages if m.role != "system"]

        from typing import Any, cast

        system_text = "\n\n".join(system_parts) if system_parts else _anthropic.NOT_GIVEN
        api_messages = cast(Any, [{"role": m.role, "content": m.content} for m in non_system])

        t0 = time.monotonic()
        response = await self._client.messages.create(
            model=self.model,
            system=cast(Any, system_text),
            messages=api_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        latency_ms = (time.monotonic() - t0) * 1000

        from anthropic.types import TextBlock

        text = "".join(block.text for block in response.content if isinstance(block, TextBlock))
        return CompletionResult(
            text=text,
            tokens_in=response.usage.input_tokens,
            tokens_out=response.usage.output_tokens,
            latency_ms=latency_ms,
            raw_response_id=response.id,
        )


if __name__ == "__main__":
    import asyncio

    async def _health_check() -> None:
        backend = AnthropicBackend()
        result = await backend.complete(
            [Message(role="user", content="Say OK and nothing else.")],
            temperature=0,
            max_tokens=16,
        )
        print(f"Response: {result.text!r}")
        print(f"Tokens in/out: {result.tokens_in}/{result.tokens_out}")
        print(f"Latency: {result.latency_ms:.0f}ms")

    asyncio.run(_health_check())
