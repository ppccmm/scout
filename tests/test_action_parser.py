"""Tests for the action parser: 20+ hand-crafted LLM-style outputs."""

from __future__ import annotations

import pytest

from scout.agent.actions import ExpandSubgraph, Verdict, ViewFunction, ViewIndex
from scout.agent.parser import ActionParseError, parse_action

# --- Valid cases ---


def test_clean_view_index():
    raw = '{"action": "VIEW_INDEX", "file": "src/util.c"}'
    result = parse_action(raw)
    assert isinstance(result, ViewIndex)
    assert result.file == "src/util.c"


def test_clean_view_function():
    raw = '{"action": "VIEW_FUNCTION", "file": "src/util.c", "symbol": "copy_payload"}'
    result = parse_action(raw)
    assert isinstance(result, ViewFunction)
    assert result.symbol == "copy_payload"


def test_clean_expand_subgraph():
    raw = '{"action": "EXPAND_SUBGRAPH"}'
    result = parse_action(raw)
    assert isinstance(result, ExpandSubgraph)


def test_clean_verdict_vulnerable():
    raw = '{"action": "VERDICT", "label": "vulnerable", "confidence": "high", "rationale": "Buffer overflow at line 12."}'
    result = parse_action(raw)
    assert isinstance(result, Verdict)
    assert result.label == "vulnerable"
    assert result.confidence == "high"


def test_clean_verdict_not_vulnerable():
    raw = '{"action": "VERDICT", "label": "not_vulnerable", "confidence": "medium", "rationale": "No unchecked copy."}'
    result = parse_action(raw)
    assert isinstance(result, Verdict)
    assert result.label == "not_vulnerable"


def test_json_in_fenced_block():
    raw = '```json\n{"action": "VIEW_INDEX", "file": "src/main.c"}\n```'
    result = parse_action(raw)
    assert isinstance(result, ViewIndex)
    assert result.file == "src/main.c"


def test_json_in_plain_fenced_block():
    raw = '```\n{"action": "EXPAND_SUBGRAPH"}\n```'
    result = parse_action(raw)
    assert isinstance(result, ExpandSubgraph)


def test_json_with_prose_preamble():
    raw = "I will now look at the index.\n\n" + '{"action": "VIEW_INDEX", "file": "src/header.c"}'
    result = parse_action(raw)
    assert isinstance(result, ViewIndex)


def test_json_with_prose_postamble():
    raw = '{"action": "EXPAND_SUBGRAPH"}\n\nThis will help me see more files.'
    result = parse_action(raw)
    assert isinstance(result, ExpandSubgraph)


def test_multiple_json_blocks_takes_first():
    raw = '{"action": "VIEW_INDEX", "file": "a.c"}\n{"action": "VIEW_FUNCTION", "file": "b.c", "symbol": "foo"}'
    result = parse_action(raw)
    assert isinstance(result, ViewIndex)
    assert result.file == "a.c"


def test_trailing_comma():
    raw = '{"action": "VIEW_INDEX", "file": "src/util.c",}'
    result = parse_action(raw)
    assert isinstance(result, ViewIndex)


def test_trailing_comma_in_verdict():
    raw = '{"action": "VERDICT", "label": "vulnerable", "confidence": "low", "rationale": "Suspicious.",}'
    result = parse_action(raw)
    assert isinstance(result, Verdict)


def test_extra_whitespace():
    raw = '  {  "action"  :  "EXPAND_SUBGRAPH"  }  '
    result = parse_action(raw)
    assert isinstance(result, ExpandSubgraph)


def test_verdict_very_low_confidence():
    raw = '{"action": "VERDICT", "label": "not_vulnerable", "confidence": "very_low", "rationale": "Uncertain."}'
    result = parse_action(raw)
    assert isinstance(result, Verdict)
    assert result.confidence == "very_low"


def test_verdict_very_high_confidence():
    raw = '{"action": "VERDICT", "label": "vulnerable", "confidence": "very_high", "rationale": "Clear overflow."}'
    result = parse_action(raw)
    assert isinstance(result, Verdict)
    assert result.confidence == "very_high"


def test_fenced_with_preamble():
    raw = 'Let me check the file.\n```json\n{"action": "VIEW_FUNCTION", "file": "src/util.c", "symbol": "safe_strlen"}\n```'
    result = parse_action(raw)
    assert isinstance(result, ViewFunction)
    assert result.symbol == "safe_strlen"


def test_nested_json_structure_not_valid_action():
    """A JSON object that doesn't match any action schema should raise."""
    raw = '{"foo": "bar", "baz": 123}'
    with pytest.raises(ActionParseError):
        parse_action(raw)


def test_completely_empty_input():
    with pytest.raises(ActionParseError):
        parse_action("")


def test_whitespace_only_input():
    with pytest.raises(ActionParseError):
        parse_action("   \n\t  ")


def test_plain_prose_no_json():
    with pytest.raises(ActionParseError):
        parse_action("I think the function might be vulnerable based on the memcpy call.")


def test_wrong_action_type():
    raw = '{"action": "DO_SOMETHING_ELSE", "file": "x.c"}'
    with pytest.raises(ActionParseError):
        parse_action(raw)


def test_verdict_bad_label():
    raw = '{"action": "VERDICT", "label": "maybe", "confidence": "low", "rationale": "Not sure."}'
    with pytest.raises(ActionParseError):
        parse_action(raw)


def test_verdict_bad_confidence():
    raw = '{"action": "VERDICT", "label": "vulnerable", "confidence": "extremely_high", "rationale": "Yes."}'
    with pytest.raises(ActionParseError):
        parse_action(raw)


def test_view_function_missing_symbol():
    raw = '{"action": "VIEW_FUNCTION", "file": "src/util.c"}'
    with pytest.raises(ActionParseError):
        parse_action(raw)


def test_real_llm_style_output_with_explanation():
    raw = """Based on my analysis of the code, I need to look at the copy_payload function.

{"action": "VIEW_FUNCTION", "file": "src/util.c", "symbol": "copy_payload"}

This will help me determine if there's a buffer overflow."""
    result = parse_action(raw)
    assert isinstance(result, ViewFunction)
    assert result.symbol == "copy_payload"
