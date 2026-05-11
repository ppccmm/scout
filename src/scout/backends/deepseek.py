"""DeepSeek-V3 backend via the OpenAI-compatible API endpoint."""

from __future__ import annotations

import asyncio
import os
import time

import httpx

from scout.backends.base import CompletionResult, Message

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"


class DeepSeekBackend:
    name = "deepseek-v3"

    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None) -> None:
        self.model = model
        self._api_key = api_key or os.environ.get("DEEPSEEK_API_KEY", "")

    async def complete(
        self,
        messages: list[Message],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> CompletionResult:
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        backoff = 1.0
        for attempt in range(5):
            t0 = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=120) as client:
                    resp = await client.post(
                        f"{DEEPSEEK_BASE_URL}/chat/completions",
                        json=payload,
                        headers=headers,
                    )
                if resp.status_code in (429, 500, 502, 503, 504):
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, 60)
                    continue
                resp.raise_for_status()
                data = resp.json()
                latency_ms = (time.monotonic() - t0) * 1000
                choice = data["choices"][0]
                usage = data.get("usage", {})
                return CompletionResult(
                    text=choice["message"]["content"],
                    tokens_in=usage.get("prompt_tokens", 0),
                    tokens_out=usage.get("completion_tokens", 0),
                    latency_ms=latency_ms,
                    raw_response_id=data.get("id", ""),
                )
            except httpx.RequestError:
                if attempt == 4:
                    raise
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)
        raise RuntimeError("DeepSeek API: max retries exceeded")


if __name__ == "__main__":
    import asyncio

    async def _health_check() -> None:
        backend = DeepSeekBackend()
        result = await backend.complete(
            [Message(role="user", content="Say OK and nothing else.")],
            temperature=0,
            max_tokens=16,
        )
        print(f"Response: {result.text!r}")
        print(f"Tokens in/out: {result.tokens_in}/{result.tokens_out}")
        print(f"Latency: {result.latency_ms:.0f}ms")

    asyncio.run(_health_check())
