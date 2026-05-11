"""Tests for the accumulated context builder."""

from __future__ import annotations

from scout.agent.context import AccumulatedContext, _truncate_to_tokens


def test_truncate_to_tokens_no_truncation():
    text = "hello world"
    assert _truncate_to_tokens(text, max_tokens=1000) == text


def test_truncate_to_tokens_truncates():
    text = "\n".join(f"line {i}" for i in range(1000))
    result = _truncate_to_tokens(text, max_tokens=100)
    assert "TRUNCATED" in result
    assert len(result) < len(text)


def test_render_user_message_contains_target():
    ctx = AccumulatedContext(
        target_file="src/util.c",
        target_function="copy_payload",
        target_source="int copy_payload(...) { memcpy(dst, src, src_len); }",
    )
    msg = ctx.render_user_message()
    assert "copy_payload" in msg
    assert "src/util.c" in msg


def test_render_user_message_contains_observations():
    ctx = AccumulatedContext(
        target_file="src/util.c",
        target_function="copy_payload",
        target_source="void f() {}",
    )
    ctx.add_observation(1, "VIEW_INDEX", {"file": "src/util.c"}, "copy_payload [lines 9-15]")
    msg = ctx.render_user_message()
    assert "VIEW_INDEX" in msg


def test_no_observations_placeholder():
    ctx = AccumulatedContext(
        target_file="a.c",
        target_function="foo",
        target_source="void foo() {}",
    )
    msg = ctx.render_user_message()
    assert "no observations" in msg.lower()


def test_render_forced_verdict_contains_reason():
    ctx = AccumulatedContext(
        target_file="a.c",
        target_function="foo",
        target_source="void foo() {}",
    )
    ctx.add_observation(1, "VIEW_FUNCTION", {"file": "a.c", "symbol": "foo"}, "body text")
    forced = ctx.render_forced_verdict("Round budget exhausted")
    assert "Round budget exhausted" in forced


def test_render_retry_contains_malformed():
    ctx = AccumulatedContext(
        target_file="a.c",
        target_function="foo",
        target_source="void foo() {}",
    )
    retry = ctx.render_retry("this was garbage output", 2)
    assert "garbage output" in retry
    assert "2" in retry
