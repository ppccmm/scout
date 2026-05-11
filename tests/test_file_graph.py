"""Tests for the file-level dependency graph builder."""

from __future__ import annotations

from pathlib import Path

from scout.indexer.file_graph import build_file_graph
from scout.indexer.repo_loader import RepoHandle

MINI_REPO = Path(__file__).parent / "fixtures" / "mini_repo"


def _make_handle(root: Path) -> RepoHandle:
    return RepoHandle(root=root, source=str(root), commit_sha="local", language_hint="c")


def test_mini_repo_file_count():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    nodes = list(fg.nodes())
    assert len(nodes) == 6, f"Expected 6 files, got {len(nodes)}: {[n.relpath for n in nodes]}"


def test_main_c_includes_header_h():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    succs = list(fg.graph.successors("src/main.c"))
    assert any("header.h" in s for s in succs), f"main.c should include header.h, got {succs}"


def test_header_c_includes_header_h():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    succs = list(fg.graph.successors("src/header.c"))
    assert any("header.h" in s for s in succs), f"header.c should include header.h, got {succs}"


def test_util_c_includes_util_h_and_common_h():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    succs = set(fg.graph.successors("src/util.c"))
    assert any("util.h" in s for s in succs), f"util.c should include util.h, got {succs}"
    assert any("common.h" in s for s in succs), f"util.c should include common.h, got {succs}"


def test_khop_subgraph_contains_expected_files():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    sub = fg.subgraph_khop("src/util.c", k=1)
    relpaths = {n.relpath for n in sub.nodes()}
    # At k=1, util.c and its direct neighbors (util.h, common.h) should be included
    assert "src/util.c" in relpaths, f"util.c should be in 1-hop subgraph: {relpaths}"
    assert any("util.h" in r for r in relpaths), f"util.h should be in 1-hop subgraph: {relpaths}"
    assert any("common.h" in r for r in relpaths), (
        f"common.h should be in 1-hop subgraph: {relpaths}"
    )


def test_khop_subgraph_k0():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    sub = fg.subgraph_khop("src/util.c", k=0)
    relpaths = {n.relpath for n in sub.nodes()}
    assert relpaths == {"src/util.c"}, f"k=0 should return only the center: {relpaths}"


def test_summary_is_nonempty():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    s = fg.summary()
    assert "util.c" in s


def test_to_json_and_from_json(tmp_path: Path):
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    out = tmp_path / "graph.json"
    fg.to_json(out)
    fg2 = type(fg).from_json(out)
    assert {n.relpath for n in fg.nodes()} == {n.relpath for n in fg2.nodes()}
    assert fg.graph.number_of_edges() == fg2.graph.number_of_edges()


def test_ambiguous_include_resolution(tmp_path: Path):
    """Two files with the same basename: resolver picks closest and logs a warning."""
    from unittest.mock import patch

    # main.c is in src/ and cannot see config.h directly; two sibling dirs both have it
    (tmp_path / "src").mkdir()
    (tmp_path / "include_a").mkdir()
    (tmp_path / "include_b").mkdir()
    (tmp_path / "include_a" / "config.h").write_text("#define A 1\n")
    (tmp_path / "include_b" / "config.h").write_text("#define B 2\n")
    (tmp_path / "src" / "main.c").write_text('#include "config.h"\n')

    handle = RepoHandle(root=tmp_path, source=str(tmp_path), commit_sha="local", language_hint="c")
    warning_calls = []

    import scout.indexer.file_graph as fg_mod

    with patch.object(
        fg_mod.log, "warning", side_effect=lambda event, **kw: warning_calls.append(event)
    ):
        fg = build_file_graph(handle)

    # Should have resolved to one of the two (closest or lex first)
    succs = list(fg.graph.successors("src/main.c"))
    assert len(succs) == 1, f"Expected exactly one resolution, got: {succs}"
    # The warning should have been emitted with event containing 'ambiguous'
    assert any("ambiguous" in str(e).lower() for e in warning_calls), (
        f"Expected ambiguous_include warning, got: {warning_calls}"
    )
