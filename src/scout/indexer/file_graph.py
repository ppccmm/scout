"""File-level dependency graph built from #include resolution.

Design decisions (CLAUDE.md section 5, rule 1):
- Angle-bracket includes are treated as external and excluded.
- Quoted includes are resolved by: same directory, then whole-repo basename match
  (closest by path distance, lexicographically first on tie).
- Ambiguous matches log a warning.
- The subgraph_khop method uses undirected BFS, since a file that is included
  by a neighbor may be as relevant as a file that the target includes.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import networkx as nx
import structlog
import tree_sitter_c as tsc
import tree_sitter_cpp as tscpp
from tree_sitter import Language, Parser

from scout.indexer.repo_loader import RepoHandle

log = structlog.get_logger()

C_LANGUAGE = Language(tsc.language())
CPP_LANGUAGE = Language(tscpp.language())

SOURCE_EXTENSIONS = {".c", ".h", ".cc", ".cpp", ".cxx", ".hh", ".hpp"}


class FileNode:
    """Metadata for one source file in the graph."""

    __slots__ = ("relpath", "language", "size_bytes")

    def __init__(self, relpath: str, language: str, size_bytes: int) -> None:
        self.relpath = relpath
        self.language = language
        self.size_bytes = size_bytes

    def __repr__(self) -> str:
        return f"FileNode({self.relpath!r})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, FileNode) and self.relpath == other.relpath

    def __hash__(self) -> int:
        return hash(self.relpath)

    def to_dict(self) -> dict:
        return {"relpath": self.relpath, "language": self.language, "size_bytes": self.size_bytes}

    @classmethod
    def from_dict(cls, d: dict) -> FileNode:
        return cls(d["relpath"], d["language"], d["size_bytes"])


class FileGraph:
    """Directed graph of source files. Edges represent #include relationships."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.graph: nx.DiGraph = nx.DiGraph()
        self._nodes: dict[str, FileNode] = {}

    def add_node(self, node: FileNode) -> None:
        self._nodes[node.relpath] = node
        self.graph.add_node(node.relpath)

    def add_edge(self, from_relpath: str, to_relpath: str) -> None:
        self.graph.add_edge(from_relpath, to_relpath)

    def nodes(self) -> Iterator[FileNode]:
        for rp in self.graph.nodes():
            yield self._nodes[rp]

    def get_node(self, relpath: str) -> FileNode | None:
        return self._nodes.get(relpath)

    def subgraph_khop(self, center_relpath: str, k: int) -> FileGraph:
        """Undirected k-hop BFS subgraph centered on center_relpath."""
        undirected = self.graph.to_undirected()
        reachable = nx.single_source_shortest_path_length(undirected, center_relpath, cutoff=k)
        sub = FileGraph(self.root)
        for rp in reachable:
            if rp in self._nodes:
                sub.add_node(self._nodes[rp])
        for u, v in self.graph.edges():
            if u in reachable and v in reachable:
                sub.add_edge(u, v)
        return sub

    def summary(self, max_files: int = 50) -> str:
        lines = [
            f"File graph: {len(self._nodes)} files, {self.graph.number_of_edges()} include edges"
        ]
        for i, node in enumerate(sorted(self._nodes.values(), key=lambda n: n.relpath)):
            if i >= max_files:
                lines.append(f"  ... ({len(self._nodes) - max_files} more files)")
                break
            neighbors = list(self.graph.successors(node.relpath))
            if neighbors:
                lines.append(f"  {node.relpath} -> {', '.join(sorted(neighbors))}")
            else:
                lines.append(f"  {node.relpath}")
        return "\n".join(lines)

    def to_json(self, path: Path) -> None:
        data = {
            "root": str(self.root),
            "nodes": [n.to_dict() for n in self._nodes.values()],
            "edges": list(self.graph.edges()),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def from_json(cls, path: Path) -> FileGraph:
        with open(path) as f:
            data = json.load(f)
        fg = cls(Path(data["root"]))
        for nd in data["nodes"]:
            fg.add_node(FileNode.from_dict(nd))
        for u, v in data["edges"]:
            fg.add_edge(u, v)
        return fg


def _detect_language(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".cc", ".cpp", ".cxx", ".hh", ".hpp"}:
        return "cpp"
    return "c"


def _parse_includes(path: Path, language: str) -> list[str]:
    """Return all quoted include targets in a source file."""
    lang = CPP_LANGUAGE if language == "cpp" else C_LANGUAGE
    parser = Parser(lang)
    try:
        source = path.read_bytes()
    except OSError:
        return []
    tree = parser.parse(source)
    includes: list[str] = []
    for node in tree.root_node.children:
        if node.type == "preproc_include":
            for child in node.children:
                if child.type == "string_literal":
                    raw = child.text.decode() if child.text else ""
                    target = raw.strip('"')
                    if target:
                        includes.append(target)
    return includes


def _path_distance(a: Path, b: Path) -> int:
    """Count the number of parts that differ between two paths."""
    try:
        rel = a.relative_to(b.parent)
        return len(rel.parts)
    except ValueError:
        return len(a.parts) + len(b.parts)


def _resolve_include(
    include_target: str,
    including_file: Path,
    root: Path,
    all_files: list[Path],
) -> Path | None:
    """Resolve a quoted include path relative to the including file."""
    # 1. Same directory
    candidate = including_file.parent / include_target
    if candidate.exists():
        return candidate.resolve()

    # 2. Basename search across the whole repo
    basename = Path(include_target).name
    matches = [f for f in all_files if f.name == basename]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0].resolve()

    # Ambiguous: warn and pick lexicographically first after sorting by path distance
    matches.sort(key=lambda m: (_path_distance(m, including_file), str(m)))
    log.warning(
        "ambiguous_include",
        target=include_target,
        file=str(including_file.relative_to(root)),
        chosen=str(matches[0].relative_to(root)),
        candidates=[str(m.relative_to(root)) for m in matches],
    )
    return matches[0].resolve()


def build_file_graph(handle: RepoHandle) -> FileGraph:
    """Walk the repo and build a directed include graph."""
    root = handle.root
    all_files = [
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in SOURCE_EXTENSIONS
    ]

    fg = FileGraph(root)
    file_map: dict[str, Path] = {}

    for fpath in all_files:
        relpath = str(fpath.relative_to(root))
        lang = _detect_language(fpath)
        size = fpath.stat().st_size
        node = FileNode(relpath, lang, size)
        fg.add_node(node)
        file_map[str(fpath.resolve())] = fpath

    for fpath in all_files:
        relpath = str(fpath.relative_to(root))
        lang = _detect_language(fpath)
        for include_target in _parse_includes(fpath, lang):
            resolved = _resolve_include(include_target, fpath, root, all_files)
            if resolved is None:
                log.debug("unresolved_include", file=relpath, target=include_target)
                continue
            resolved_rel = str(resolved.relative_to(root))
            if resolved_rel in {n.relpath for n in fg.nodes()}:
                fg.add_edge(relpath, resolved_rel)

    log.info(
        "file_graph_built",
        files=len(list(fg.nodes())),
        edges=fg.graph.number_of_edges(),
    )
    return fg
