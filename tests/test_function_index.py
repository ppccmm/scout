"""Tests for the function-level index builder."""

from __future__ import annotations

from pathlib import Path

from scout.indexer.file_graph import build_file_graph
from scout.indexer.function_index import index_file, index_repo
from scout.indexer.repo_loader import RepoHandle

MINI_REPO = Path(__file__).parent / "fixtures" / "mini_repo"


def _make_handle(root: Path) -> RepoHandle:
    return RepoHandle(root=root, source=str(root), commit_sha="local", language_hint="c")


def test_util_c_indexes_copy_payload():
    path = MINI_REPO / "src" / "util.c"
    fi = index_file(path, "c")
    names = [f.name for f in fi.functions]
    assert "copy_payload" in names, f"Expected copy_payload, got: {names}"


def test_util_c_copy_payload_line_range():
    path = MINI_REPO / "src" / "util.c"
    fi = index_file(path, "c")
    fn = fi.get_function("copy_payload")
    assert fn is not None
    assert fn.start_line > 0
    assert fn.end_line >= fn.start_line


def test_util_c_indexes_safe_strlen():
    path = MINI_REPO / "src" / "util.c"
    fi = index_file(path, "c")
    names = [f.name for f in fi.functions]
    assert "safe_strlen" in names, f"Expected safe_strlen, got: {names}"


def test_header_c_intra_file_callmap():
    """parse_header in header.c should call read_u32 (same file) and copy_payload (different file).
    The intra-file call map should capture read_u32.
    """
    path = MINI_REPO / "src" / "header.c"
    fi = index_file(path, "c")
    fn = fi.get_function("parse_header")
    assert fn is not None, "parse_header should be indexed"
    # read_u32 is defined in the same file, so it should appear in intra_file_callees
    assert "read_u32" in fn.intra_file_callees, (
        f"Expected read_u32 in callees of parse_header, got: {fn.intra_file_callees}"
    )


def test_forward_declarations_not_indexed():
    """util.h contains only forward declarations; it should have no functions in the index."""
    path = MINI_REPO / "src" / "util.h"
    fi = index_file(path, "c")
    assert fi.functions == [], f"Expected no functions in util.h, got: {fi.functions}"


def test_repo_index_saves_and_loads(tmp_path: Path):
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    repo_idx = index_repo(handle, fg)

    assert len(repo_idx.file_indexes) > 0

    from scout.indexer.function_index import RepoIndex

    cache_dir = handle.root / "_scout_index"
    loaded = RepoIndex.load(handle.root, cache_dir)
    assert set(loaded.file_indexes.keys()) == set(repo_idx.file_indexes.keys())


def test_repo_index_total_function_count():
    handle = _make_handle(MINI_REPO)
    fg = build_file_graph(handle)
    repo_idx = index_repo(handle, fg)
    total = sum(len(fi.functions) for fi in repo_idx.file_indexes.values())
    # main.c: 1 (main), header.c: 2 (read_u32 + parse_header), util.c: 2 (copy_payload + safe_strlen)
    assert total >= 5, f"Expected at least 5 functions, got {total}"
