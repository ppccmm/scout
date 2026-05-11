"""Configuration loader for SCOUT. Reads YAML config files and environment variables."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings


class ScoutConfig(BaseSettings):
    """Runtime configuration for a SCOUT analysis run."""

    # Graph parameters
    k0: int = Field(default=1, description="Initial BFS hop radius around target file")
    kmax: int = Field(default=10, description="Maximum BFS hop radius")

    # Loop budget
    max_rounds: int = Field(default=20, alias="T", description="Maximum exploration rounds")

    # LLM parameters
    temperature: float = Field(default=0.0, description="LLM sampling temperature")
    max_tokens: int = Field(default=4096, description="Max tokens per LLM call")

    # Per-action observation limits (CLAUDE.md section 5, rule 7)
    view_function_token_limit: int = Field(default=4000)
    view_index_entry_limit: int = Field(default=200)

    # Retry policy (CLAUDE.md section 5, rule 5)
    max_parse_retries: int = Field(default=3)

    # Storage
    cache_dir: Path = Field(default=Path("data/repos_cache"))
    results_dir: Path = Field(default=Path("results/traces"))

    # Backend
    backend: str = Field(default="deepseek-v3")

    model_config = {"populate_by_name": True}


def load_config(path: Path | None = None, overrides: dict[str, Any] | None = None) -> ScoutConfig:
    """Load config from a YAML file, then apply any dict overrides."""
    data: dict[str, Any] = {}
    if path is not None:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
    if overrides:
        data.update(overrides)
    return ScoutConfig(**data)
