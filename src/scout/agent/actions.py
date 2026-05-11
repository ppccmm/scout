"""Action dataclasses and the discriminated union for the SCOUT agent.

The agent can emit exactly one of four actions per round:
- VIEW_INDEX: inspect the function list for a file
- VIEW_FUNCTION: retrieve the source of a specific function
- EXPAND_SUBGRAPH: increase the BFS hop radius by 1
- VERDICT: terminate the loop with a label and rationale
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class ViewIndex(BaseModel):
    action: Literal["VIEW_INDEX"] = "VIEW_INDEX"
    file: str = Field(description="Relative path to the file whose function index to view")


class ViewFunction(BaseModel):
    action: Literal["VIEW_FUNCTION"] = "VIEW_FUNCTION"
    file: str = Field(description="Relative path to the file containing the function")
    symbol: str = Field(description="Name of the function to retrieve")


class ExpandSubgraph(BaseModel):
    action: Literal["EXPAND_SUBGRAPH"] = "EXPAND_SUBGRAPH"


CONFIDENCE_LEVELS = Literal["very_low", "low", "medium", "high", "very_high"]
CONFIDENCE_MAP: dict[str, float] = {
    "very_low": 0.1,
    "low": 0.3,
    "medium": 0.5,
    "high": 0.7,
    "very_high": 0.9,
}


class Verdict(BaseModel):
    action: Literal["VERDICT"] = "VERDICT"
    label: Literal["vulnerable", "not_vulnerable"] = Field(
        description="Whether the target function is vulnerable"
    )
    confidence: CONFIDENCE_LEVELS = Field(
        description="Confidence level: very_low, low, medium, high, or very_high"
    )
    rationale: str = Field(description="Explanation of the verdict (1-3 sentences)")


Action = Annotated[
    ViewIndex | ViewFunction | ExpandSubgraph | Verdict,
    Field(discriminator="action"),
]


def parse_action_dict(data: dict) -> ViewIndex | ViewFunction | ExpandSubgraph | Verdict:
    """Validate a dict as one of the four actions."""
    action_type = data.get("action", "")
    if action_type == "VIEW_INDEX":
        return ViewIndex.model_validate(data)
    if action_type == "VIEW_FUNCTION":
        return ViewFunction.model_validate(data)
    if action_type == "EXPAND_SUBGRAPH":
        return ExpandSubgraph.model_validate(data)
    if action_type == "VERDICT":
        return Verdict.model_validate(data)
    raise ValueError(f"Unknown action type: {action_type!r}")


def action_json_schema() -> str:
    """Return a human-readable JSON schema for all four actions."""
    schema = {
        "actions": [
            {
                "action": "VIEW_INDEX",
                "file": "<relative path to source file>",
                "description": "List all functions defined in the given file.",
            },
            {
                "action": "VIEW_FUNCTION",
                "file": "<relative path to source file>",
                "symbol": "<function name>",
                "description": "Retrieve the full source of the named function.",
            },
            {
                "action": "EXPAND_SUBGRAPH",
                "description": "Increase the BFS hop radius by 1, adding more adjacent files.",
            },
            {
                "action": "VERDICT",
                "label": "vulnerable | not_vulnerable",
                "confidence": "very_low | low | medium | high | very_high",
                "rationale": "<1-3 sentences explaining the verdict>",
                "description": "Terminate exploration and emit the final verdict.",
            },
        ]
    }
    return json.dumps(schema, indent=2)
