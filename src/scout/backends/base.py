"""LLM backend protocol and shared types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class Message:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass
class CompletionResult:
    text: str
    tokens_in: int
    tokens_out: int
    latency_ms: float
    raw_response_id: str = ""


@runtime_checkable
class LLMBackend(Protocol):
    name: str

    async def complete(
        self,
        messages: list[Message],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> CompletionResult: ...
