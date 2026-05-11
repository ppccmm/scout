"""Smoke test: end-to-end run against mini_repo with a real LLM backend.

Skipped in CI unless SCOUT_LIVE=1 is set.
Mark: @pytest.mark.live
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

MINI_REPO = Path(__file__).parent / "fixtures" / "mini_repo"


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("SCOUT_LIVE"), reason="Set SCOUT_LIVE=1 to run live tests")
async def test_smoke_deepseek(tmp_path: Path):
    """Full SCOUT run on copy_payload with DeepSeek backend."""

    from scout.agent.loop import ScoutTarget, run_scout
    from scout.backends.deepseek import DeepSeekBackend
    from scout.config import ScoutConfig
    from scout.indexer.file_graph import build_file_graph
    from scout.indexer.function_index import index_repo
    from scout.indexer.repo_loader import RepoHandle

    handle = RepoHandle(
        root=MINI_REPO,
        source=str(MINI_REPO),
        commit_sha="local",
        language_hint="c",
    )
    fg = build_file_graph(handle)
    ri = index_repo(handle, fg)

    cfg = ScoutConfig(results_dir=tmp_path, max_rounds=10, k0=1, kmax=5)
    target = ScoutTarget(
        repo_handle=handle,
        file_relpath="src/util.c",
        function_name="copy_payload",
    )

    backend = DeepSeekBackend()
    result = await run_scout(target, ri, fg, backend, cfg)

    assert result.trace_path.exists()
    import json

    trace_lines = [json.loads(raw) for raw in result.trace_path.read_text().splitlines()]
    assert len(trace_lines) >= 2, "Trace should have at least one round line plus a final line"

    # At least one non-verdict action must have occurred
    actions = [rec.get("action") for rec in trace_lines if rec.get("round") != "final"]
    non_verdict = [a for a in actions if a not in ("VERDICT", None)]
    assert len(non_verdict) >= 1, f"Expected at least one exploratory action, got: {actions}"

    # Final line should have a verdict
    final = trace_lines[-1]
    assert final.get("verdict") in ("vulnerable", "not_vulnerable")
