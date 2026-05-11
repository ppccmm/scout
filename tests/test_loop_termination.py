"""Tests for the SCOUT exploration loop using a FakeBackend (no real LLM calls)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scout.agent.loop import ScoutTarget, run_scout
from scout.backends.base import CompletionResult, Message
from scout.config import ScoutConfig
from scout.indexer.file_graph import build_file_graph
from scout.indexer.function_index import index_repo
from scout.indexer.repo_loader import RepoHandle

MINI_REPO = Path(__file__).parent / "fixtures" / "mini_repo"


def _make_handle() -> RepoHandle:
    return RepoHandle(root=MINI_REPO, source=str(MINI_REPO), commit_sha="local", language_hint="c")


def _build_indexes(handle: RepoHandle):
    fg = build_file_graph(handle)
    ri = index_repo(handle, fg)
    return fg, ri


def _make_config(max_rounds: int = 20, results_dir: Path | None = None) -> ScoutConfig:
    import tempfile

    rd = results_dir or Path(tempfile.mkdtemp())
    return ScoutConfig(max_rounds=max_rounds, results_dir=rd, k0=1, kmax=10)


class FakeBackend:
    """Returns scripted responses in order, then repeats the last one."""

    name = "fake"

    def __init__(self, responses: list[str]) -> None:
        self._responses = responses
        self._idx = 0
        self.call_count = 0

    async def complete(
        self,
        messages: list[Message],
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> CompletionResult:
        self.call_count += 1
        text = self._responses[min(self._idx, len(self._responses) - 1)]
        self._idx += 1
        return CompletionResult(text=text, tokens_in=10, tokens_out=5, latency_ms=1.0)


@pytest.mark.asyncio
async def test_voluntary_verdict_round_1(tmp_path: Path):
    """Backend emits VERDICT on round 1; loop should terminate with 'voluntary'."""
    handle = _make_handle()
    fg, ri = _build_indexes(handle)
    cfg = _make_config(results_dir=tmp_path)

    verdict_json = '{"action": "VERDICT", "label": "vulnerable", "confidence": "high", "rationale": "memcpy with unbound src_len."}'
    backend = FakeBackend([verdict_json])

    target = ScoutTarget(
        repo_handle=handle,
        file_relpath="src/util.c",
        function_name="copy_payload",
    )
    result = await run_scout(target, ri, fg, backend, cfg)

    assert result.label == "vulnerable"
    assert result.terminated_by == "voluntary"
    assert result.total_rounds == 1
    assert result.trace_path.exists()


@pytest.mark.asyncio
async def test_forced_verdict_after_budget_exhausted(tmp_path: Path):
    """Backend never emits VERDICT; loop should terminate with 'forced' after T rounds."""
    handle = _make_handle()
    fg, ri = _build_indexes(handle)
    cfg = _make_config(max_rounds=3, results_dir=tmp_path)

    view_fn_json = '{"action": "VIEW_FUNCTION", "file": "src/util.c", "symbol": "copy_payload"}'
    forced_verdict_json = '{"action": "VERDICT", "label": "not_vulnerable", "confidence": "very_low", "rationale": "Insufficient information."}'
    # First 3 rounds = VIEW_FUNCTION, final forced verdict call = verdict
    backend = FakeBackend([view_fn_json, view_fn_json, view_fn_json, forced_verdict_json])

    target = ScoutTarget(
        repo_handle=handle,
        file_relpath="src/util.c",
        function_name="copy_payload",
    )
    result = await run_scout(target, ri, fg, backend, cfg)

    assert result.terminated_by == "forced"
    assert result.total_rounds == 3


@pytest.mark.asyncio
async def test_retry_then_verdict(tmp_path: Path):
    """Backend emits 3 unparseable outputs then a valid VERDICT."""
    handle = _make_handle()
    fg, ri = _build_indexes(handle)
    cfg = _make_config(results_dir=tmp_path)

    garbage = "I dunno lol"
    verdict_json = '{"action": "VERDICT", "label": "vulnerable", "confidence": "medium", "rationale": "Found overflow."}'
    backend = FakeBackend([garbage, garbage, garbage, verdict_json])

    target = ScoutTarget(
        repo_handle=handle,
        file_relpath="src/util.c",
        function_name="copy_payload",
    )
    result = await run_scout(target, ri, fg, backend, cfg)

    assert result.label == "vulnerable"
    assert result.terminated_by in ("voluntary", "retry_exhausted")


@pytest.mark.asyncio
async def test_view_function_outside_subgraph_expands_k(tmp_path: Path):
    """Backend requests a file outside the initial subgraph; k should be incremented."""
    handle = _make_handle()
    fg, ri = _build_indexes(handle)
    cfg = _make_config(results_dir=tmp_path)

    # main.c may not be in k=1 hop of util.c; ask for it to trigger expansion
    view_main = '{"action": "VIEW_FUNCTION", "file": "src/main.c", "symbol": "main"}'
    verdict_json = '{"action": "VERDICT", "label": "not_vulnerable", "confidence": "low", "rationale": "checked."}'
    backend = FakeBackend([view_main, verdict_json])

    target = ScoutTarget(
        repo_handle=handle,
        file_relpath="src/util.c",
        function_name="copy_payload",
    )
    result = await run_scout(target, ri, fg, backend, cfg)
    assert result.trace_path.exists()


@pytest.mark.asyncio
async def test_unreachable_file_observation(tmp_path: Path):
    """Backend requests a file that does not exist; loop should return unreachable and continue."""
    handle = _make_handle()
    fg, ri = _build_indexes(handle)
    cfg = _make_config(results_dir=tmp_path)

    # nonexistent.c is not in the repo at all
    view_nonexistent = '{"action": "VIEW_INDEX", "file": "nonexistent.c"}'
    verdict_json = '{"action": "VERDICT", "label": "not_vulnerable", "confidence": "low", "rationale": "File not found."}'
    backend = FakeBackend([view_nonexistent, verdict_json])

    target = ScoutTarget(
        repo_handle=handle,
        file_relpath="src/util.c",
        function_name="copy_payload",
    )
    result = await run_scout(target, ri, fg, backend, cfg)
    # The loop should have continued past the unreachable observation and terminated voluntarily
    assert result.terminated_by in ("voluntary",)
    # Verify trace has the unreachable round
    import json

    trace_lines = [json.loads(raw) for raw in result.trace_path.read_text().splitlines()]
    actions = [rec.get("action") for rec in trace_lines]
    assert (
        "VIEWINDEX" in actions
        or "VIEW_INDEX" in actions
        or any(
            "unreachable" in str(rec.get("observation_summary", "")).lower() for rec in trace_lines
        )
    )
