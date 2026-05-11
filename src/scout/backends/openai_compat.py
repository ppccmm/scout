"""OpenAI GPT-4o backend using the official openai SDK."""

from __future__ import annotations

import os
import time

from openai import AsyncOpenAI

from scout.backends.base import CompletionResult, Message

DEFAULT_MODEL = "gpt-4o"


class OpenAIBackend:
    name = "gpt-4o"

    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None) -> None:
        self.model = model
        # Use a placeholder key to avoid OpenAI SDK raising at init time;
        # real calls will fail if OPENAI_API_KEY is not a valid key.
        key = api_key or os.environ.get("OPENAI_API_KEY") or "sk-placeholder"
        self._client = AsyncOpenAI(api_key=key)

    async def complete(
        self,
        messages: list[Message],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> CompletionResult:
        from typing import Any, cast

        api_messages = cast(Any, [{"role": m.role, "content": m.content} for m in messages])
        t0 = time.monotonic()
        response = await self._client.chat.completions.create(
            model=self.model,
            messages=api_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        latency_ms = (time.monotonic() - t0) * 1000
        choice = response.choices[0]
        usage = response.usage
        return CompletionResult(
            text=choice.message.content or "",
            tokens_in=usage.prompt_tokens if usage else 0,
            tokens_out=usage.completion_tokens if usage else 0,
            latency_ms=latency_ms,
            raw_response_id=response.id,
        )


if __name__ == "__main__":
    import asyncio

    async def _health_check() -> None:
        backend = OpenAIBackend()
        result = await backend.complete(
            [Message(role="user", content="Say OK and nothing else.")],
            temperature=0,
            max_tokens=16,
        )
        print(f"Response: {result.text!r}")
        print(f"Tokens in/out: {result.tokens_in}/{result.tokens_out}")
        print(f"Latency: {result.latency_ms:.0f}ms")

    asyncio.run(_health_check())
