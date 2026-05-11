"""Robust JSON action parser with retry logic.

Handles: clean JSON, JSON in fenced blocks, JSON with prose preamble,
multiple JSON blocks (take first), trailing commas (best effort),
and single-quoted JSON (best effort).
"""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from scout.agent.actions import (
    ExpandSubgraph,
    Verdict,
    ViewFunction,
    ViewIndex,
    parse_action_dict,
)

# Type alias for the union of all action types
AnyAction = ViewIndex | ViewFunction | ExpandSubgraph | Verdict


class ActionParseError(Exception):
    """Raised when the LLM output cannot be parsed into a valid action."""

    def __init__(self, message: str, raw: str) -> None:
        super().__init__(message)
        self.raw = raw


_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_OBJECT_RE = re.compile(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)?\}", re.DOTALL)
_TRAILING_COMMA_RE = re.compile(r",\s*([\]}])")


def _strip_trailing_commas(s: str) -> str:
    return _TRAILING_COMMA_RE.sub(r"\1", s)


def _try_single_quote_fix(s: str) -> str:
    """Best-effort conversion of single-quoted JSON to double-quoted."""
    # Replace single-quoted string values with double-quoted ones
    return re.sub(r"'([^']*)'", lambda m: '"' + m.group(1).replace('"', '\\"') + '"', s)


def _extract_candidates(raw: str) -> list[str]:
    """Return JSON object candidates extracted from raw text, in priority order."""
    candidates: list[str] = []

    # 1. Fenced code blocks
    for m in _FENCE_RE.finditer(raw):
        candidates.append(m.group(1).strip())

    # 2. All balanced brace groups (simplistic, handles one level of nesting)
    for m in _OBJECT_RE.finditer(raw):
        candidates.append(m.group(0).strip())

    # 3. The whole string as a last resort
    candidates.append(raw.strip())
    return candidates


def _try_parse(candidate: str) -> AnyAction | None:
    """Try all cleaning strategies on one candidate string."""
    attempts = [
        candidate,
        _strip_trailing_commas(candidate),
        _try_single_quote_fix(candidate),
        _strip_trailing_commas(_try_single_quote_fix(candidate)),
    ]
    for text in attempts:
        try:
            data = json.loads(text)
            return parse_action_dict(data)
        except (json.JSONDecodeError, ValueError, ValidationError, KeyError):
            continue
    return None


def parse_action(raw: str) -> AnyAction:
    """Parse LLM output into an action. Raises ActionParseError on failure."""
    if not raw or not raw.strip():
        raise ActionParseError("Empty LLM response", raw)

    for candidate in _extract_candidates(raw):
        result = _try_parse(candidate)
        if result is not None:
            return result

    raise ActionParseError("Could not parse a valid action from output", raw)
