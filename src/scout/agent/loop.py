"""Algorithm 1 from the SCOUT paper: the exploration loop.

The agent receives a target function and explores the repository
by calling one of four actions per round until it emits VERDICT
or the round budget T is exhausted.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

import structlog

from scout.agent.actions import (
    ExpandSubgraph,
    Verdict,
    ViewFunction,
    ViewIndex,
    action_json_schema,
)
from scout.agent.context import AccumulatedContext
from scout.agent.parser import ActionParseError, parse_action
from scout.agent.prompts import load_prompt
from scout.agent.tracer import Tracer
from scout.backends.base import LLMBackend, Message
from scout.config import ScoutConfig
from scout.indexer.file_graph import FileGraph
from scout.indexer.function_index import RepoIndex
from scout.indexer.repo_loader import RepoHandle

log = structlog.get_logger()

CONFIDENCE_MAP = {
    "very_low": 0.1,
    "low": 0.3,
    "medium": 0.5,
    "high": 0.7,
    "very_high": 0.9,
}


@dataclass
class ScoutTarget:
    repo_handle: RepoHandle
    file_relpath: str
    function_name: str


@dataclass
class ScoutResult:
    label: str
    confidence_score: float
    rationale: str
    trace_path: Path
    total_rounds: int
    total_tokens: int
    terminated_by: str  # "voluntary" | "forced" | "retry_exhausted"


async def run_scout(
    target: ScoutTarget,
    repo_index: RepoIndex,
    file_graph: FileGraph,
    backend: LLMBackend,
    config: ScoutConfig,
) -> ScoutResult:
    """Run the SCOUT exploration loop (Algorithm 1)."""
    run_id = uuid.uuid4().hex[:8]
    trace_path = config.results_dir / run_id / f"{target.function_name}.jsonl"

    system_prompt = load_prompt("system_v1.md").render(action_schema=action_json_schema())

    fn_info = repo_index.get_function(target.file_relpath, target.function_name)
    target_source = (
        fn_info.body_text if fn_info else f"# Function {target.function_name!r} not found in index"
    )

    ctx = AccumulatedContext(
        target_file=target.file_relpath,
        target_function=target.function_name,
        target_source=target_source,
        view_function_token_limit=config.view_function_token_limit,
        view_index_entry_limit=config.view_index_entry_limit,
    )

    # Build initial k0-hop subgraph
    k = config.k0
    subgraph = file_graph.subgraph_khop(target.file_relpath, k)
    ctx.update_subgraph(subgraph)

    # Set initial file index for the target file
    target_fi = repo_index.file_indexes.get(target.file_relpath)
    if target_fi is not None:
        ctx.update_file_index(target_fi)

    total_tokens = 0
    round_num = 0

    with Tracer(trace_path) as tracer:
        for round_num in range(1, config.max_rounds + 1):
            user_message = ctx.render_user_message()
            messages = [
                Message(role="system", content=system_prompt),
                Message(role="user", content=user_message),
            ]

            # Parse with retry policy
            action = None
            terminated_by = "forced"
            parse_retries = 0

            for attempt in range(config.max_parse_retries + 1):
                result = await backend.complete(
                    messages,
                    temperature=config.temperature,
                    max_tokens=config.max_tokens,
                )
                total_tokens += result.tokens_in + result.tokens_out

                try:
                    action = parse_action(result.text)
                    break
                except ActionParseError:
                    parse_retries += 1
                    log.warning(
                        "parse_failure",
                        round=round_num,
                        attempt=attempt + 1,
                        raw=result.text[:200],
                    )
                    tracer.log_round(
                        round_num=round_num,
                        action="PARSE_ERROR",
                        args={"attempt": attempt + 1},
                        observation_summary=result.text[:200],
                        tokens_in=result.tokens_in,
                        tokens_out=result.tokens_out,
                        latency_ms=result.latency_ms,
                        raw_response_id=result.raw_response_id,
                    )
                    if attempt < config.max_parse_retries:
                        retry_msg = ctx.render_retry(result.text, attempt + 1)
                        messages = [
                            Message(role="system", content=system_prompt),
                            Message(role="user", content=user_message),
                            Message(role="assistant", content=result.text),
                            Message(role="user", content=retry_msg),
                        ]

            if action is None:
                # All retries exhausted: force a verdict
                log.warning("retry_exhausted", round=round_num)
                forced_msg = ctx.render_forced_verdict("Parse retries exhausted")
                force_result = await backend.complete(
                    [
                        Message(role="system", content=system_prompt),
                        Message(role="user", content=forced_msg),
                    ],
                    temperature=config.temperature,
                    max_tokens=config.max_tokens,
                )
                total_tokens += force_result.tokens_in + force_result.tokens_out
                try:
                    action = parse_action(force_result.text)
                except ActionParseError:
                    action = Verdict(
                        label="not_vulnerable",
                        confidence="very_low",
                        rationale="Parse retries exhausted; defaulting to not_vulnerable.",
                    )
                terminated_by = "retry_exhausted"

            # Dispatch the action
            obs_summary = ""

            if isinstance(action, Verdict):
                tracer.log_round(
                    round_num=round_num,
                    action="VERDICT",
                    args={"label": action.label, "confidence": action.confidence},
                    observation_summary=action.rationale[:300],
                    tokens_in=result.tokens_in if parse_retries == 0 else 0,
                    tokens_out=result.tokens_out if parse_retries == 0 else 0,
                    latency_ms=result.latency_ms if parse_retries == 0 else 0,
                    raw_response_id=result.raw_response_id if parse_retries == 0 else "",
                )
                tracer.log_final(
                    label=action.label,
                    confidence=action.confidence,
                    rationale=action.rationale,
                    total_rounds=round_num,
                    total_tokens=total_tokens,
                    terminated_by="voluntary"
                    if terminated_by != "retry_exhausted"
                    else terminated_by,
                )
                return ScoutResult(
                    label=action.label,
                    confidence_score=CONFIDENCE_MAP.get(action.confidence, 0.5),
                    rationale=action.rationale,
                    trace_path=trace_path,
                    total_rounds=round_num,
                    total_tokens=total_tokens,
                    terminated_by="voluntary"
                    if terminated_by != "retry_exhausted"
                    else terminated_by,
                )

            elif isinstance(action, ViewIndex):
                file_rp = action.file
                if file_rp not in {n.relpath for n in subgraph.nodes()}:
                    if k < config.kmax:
                        k += 1
                        subgraph = file_graph.subgraph_khop(target.file_relpath, k)
                        ctx.update_subgraph(subgraph)
                if file_rp not in {n.relpath for n in subgraph.nodes()}:
                    obs_summary = f'{{"type": "unreachable", "requested": "{file_rp}"}}'
                else:
                    fi = repo_index.file_indexes.get(file_rp)
                    if fi is None:
                        obs_summary = f"No index found for {file_rp}"
                    else:
                        ctx.update_file_index(fi)
                        lines = [f"Functions in {fi.relpath}:"]
                        for fn in fi.functions[: config.view_index_entry_limit]:
                            lines.append(f"  {fn.name}  [lines {fn.start_line}-{fn.end_line}]")
                        obs_summary = "\n".join(lines)

                ctx.add_observation(round_num, "VIEW_INDEX", {"file": file_rp}, obs_summary)

            elif isinstance(action, ViewFunction):
                file_rp = action.file
                sym = action.symbol
                if file_rp not in {n.relpath for n in subgraph.nodes()}:
                    if k < config.kmax:
                        k += 1
                        subgraph = file_graph.subgraph_khop(target.file_relpath, k)
                        ctx.update_subgraph(subgraph)
                if file_rp not in {n.relpath for n in subgraph.nodes()}:
                    obs_summary = f'{{"type": "unreachable", "requested": "{file_rp}::{sym}"}}'
                else:
                    fn_info2 = repo_index.get_function(file_rp, sym)
                    if fn_info2 is None:
                        obs_summary = f"Function {sym!r} not found in {file_rp}"
                    else:
                        obs_summary = fn_info2.body_text

                ctx.add_observation(
                    round_num, "VIEW_FUNCTION", {"file": file_rp, "symbol": sym}, obs_summary
                )

            elif isinstance(action, ExpandSubgraph):
                if k < config.kmax:
                    k += 1
                    subgraph = file_graph.subgraph_khop(target.file_relpath, k)
                    ctx.update_subgraph(subgraph)
                    obs_summary = f"Subgraph expanded to k={k}. {subgraph.summary()}"
                else:
                    obs_summary = f"Already at kmax={config.kmax}; cannot expand further."
                ctx.add_observation(round_num, "EXPAND_SUBGRAPH", {}, obs_summary)

            tracer.log_round(
                round_num=round_num,
                action=action.__class__.__name__.upper(),
                args=action.model_dump(exclude={"action"}),
                observation_summary=obs_summary[:500],
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                latency_ms=result.latency_ms,
                raw_response_id=result.raw_response_id,
            )

        # Round budget exhausted
        log.warning("round_budget_exhausted", rounds=config.max_rounds)
        forced_msg = ctx.render_forced_verdict(f"Round budget T={config.max_rounds} exhausted")
        force_result = await backend.complete(
            [
                Message(role="system", content=system_prompt),
                Message(role="user", content=forced_msg),
            ],
            temperature=config.temperature,
            max_tokens=config.max_tokens,
        )
        total_tokens += force_result.tokens_in + force_result.tokens_out
        try:
            forced_action = parse_action(force_result.text)
        except ActionParseError:
            forced_action = Verdict(
                label="not_vulnerable",
                confidence="very_low",
                rationale=f"Round budget exhausted after {config.max_rounds} rounds; defaulting to not_vulnerable.",
            )

        verdict = (
            forced_action
            if isinstance(forced_action, Verdict)
            else Verdict(
                label="not_vulnerable",
                confidence="very_low",
                rationale="Non-verdict action returned during forced verdict; defaulting.",
            )
        )

        tracer.log_final(
            label=verdict.label,
            confidence=verdict.confidence,
            rationale=verdict.rationale,
            total_rounds=round_num,
            total_tokens=total_tokens,
            terminated_by="forced",
        )
        return ScoutResult(
            label=verdict.label,
            confidence_score=CONFIDENCE_MAP.get(verdict.confidence, 0.5),
            rationale=verdict.rationale,
            trace_path=trace_path,
            total_rounds=round_num,
            total_tokens=total_tokens,
            terminated_by="forced",
        )
