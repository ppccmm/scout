"""Accumulated context builder for the SCOUT agent loop.

Handles per-round user message assembly and observation truncation
per CLAUDE.md section 5, rule 7.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from scout.agent.prompts import load_prompt
from scout.indexer.file_graph import FileGraph
from scout.indexer.function_index import FileIndex

TOKENS_PER_CHAR_ESTIMATE = 0.25


def _estimate_tokens(text: str) -> int:
    return int(len(text) * TOKENS_PER_CHAR_ESTIMATE)


def _truncate_to_tokens(text: str, max_tokens: int) -> str:
    max_chars = int(max_tokens / TOKENS_PER_CHAR_ESTIMATE)
    if len(text) <= max_chars:
        return text
    lines = text.split("\n")
    result_lines: list[str] = []
    chars = 0
    for line in lines:
        if chars + len(line) > max_chars:
            remaining = len(lines) - len(result_lines)
            result_lines.append(f"[... TRUNCATED, {remaining} more lines ...]")
            break
        result_lines.append(line)
        chars += len(line) + 1
    return "\n".join(result_lines)


@dataclass
class Observation:
    round_num: int
    action: str
    args: dict
    content: str


@dataclass
class AccumulatedContext:
    """Holds everything the agent has seen so far in one exploration run."""

    target_file: str
    target_function: str
    target_source: str
    view_function_token_limit: int = 4000
    view_index_entry_limit: int = 200

    observations: list[Observation] = field(default_factory=list)
    _current_subgraph: FileGraph | None = field(default=None, repr=False)
    _current_file_index: FileIndex | None = field(default=None, repr=False)

    def update_subgraph(self, fg: FileGraph) -> None:
        self._current_subgraph = fg

    def update_file_index(self, fi: FileIndex) -> None:
        self._current_file_index = fi

    def add_observation(self, round_num: int, action: str, args: dict, content: str) -> None:
        truncated = _truncate_to_tokens(content, self.view_function_token_limit)
        self.observations.append(Observation(round_num, action, args, truncated))

    def _subgraph_summary(self) -> str:
        if self._current_subgraph is None:
            return "(no subgraph yet)"
        return self._current_subgraph.summary()

    def _file_index_summary(self) -> str:
        if self._current_file_index is None:
            return "(no file index yet)"
        fns = self._current_file_index.functions
        if not fns:
            return "(no functions indexed for this file)"
        lines = [f"Functions in {self._current_file_index.relpath}:"]
        for fn in fns[: self.view_index_entry_limit]:
            lines.append(f"  {fn.name}  [lines {fn.start_line}-{fn.end_line}]")
        if len(fns) > self.view_index_entry_limit:
            lines.append(f"  ... ({len(fns) - self.view_index_entry_limit} more)")
        return "\n".join(lines)

    def _observations_text(self) -> str:
        if not self.observations:
            return "(no observations yet)"
        parts: list[str] = []
        for obs in self.observations:
            parts.append(f"[Round {obs.round_num}] {obs.action}({obs.args})")
            parts.append(obs.content)
        return "\n\n".join(parts)

    def render_user_message(self) -> str:
        prompt = load_prompt("action_select_v1.md")
        return prompt.render(
            target_file=self.target_file,
            target_function=self.target_function,
            target_source=_truncate_to_tokens(self.target_source, self.view_function_token_limit),
            subgraph_summary=self._subgraph_summary(),
            file_index=self._file_index_summary(),
            observations=self._observations_text(),
        )

    def render_forced_verdict(self, reason: str) -> str:
        prompt = load_prompt("forced_verdict_v1.md")
        return prompt.render(
            reason=reason,
            target_file=self.target_file,
            target_function=self.target_function,
            observations=self._observations_text(),
        )

    def render_retry(self, malformed_output: str, attempt_number: int) -> str:
        prompt = load_prompt("retry_v1.md")
        return prompt.render(
            malformed_output=malformed_output,
            attempt_number=str(attempt_number),
        )
