"""JSONL trace writer for SCOUT exploration runs."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class Tracer:
    """Writes one JSONL line per round to a trace file."""

    def __init__(self, out_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        self._path = out_path
        self._file = open(out_path, "w")
        self._start_time = time.time()

    def log_round(
        self,
        round_num: int,
        action: str,
        args: dict[str, Any],
        observation_summary: str,
        tokens_in: int,
        tokens_out: int,
        latency_ms: float,
        raw_response_id: str = "",
    ) -> None:
        record = {
            "round": round_num,
            "action": action,
            "args": args,
            "observation_summary": observation_summary[:500],
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "latency_ms": round(latency_ms, 1),
            "raw_response_id": raw_response_id,
        }
        self._file.write(json.dumps(record) + "\n")
        self._file.flush()

    def log_final(
        self,
        label: str,
        confidence: str,
        rationale: str,
        total_rounds: int,
        total_tokens: int,
        terminated_by: str,
    ) -> None:
        total_ms = (time.time() - self._start_time) * 1000
        record = {
            "round": "final",
            "verdict": label,
            "confidence": confidence,
            "rationale": rationale,
            "total_rounds": total_rounds,
            "total_tokens": total_tokens,
            "total_latency_ms": round(total_ms, 1),
            "terminated_by": terminated_by,
        }
        self._file.write(json.dumps(record) + "\n")
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> Tracer:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    @property
    def path(self) -> Path:
        return self._path
