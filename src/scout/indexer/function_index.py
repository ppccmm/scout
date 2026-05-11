"""Function-level index: tree-sitter extraction of function definitions and intra-file call maps.

Design decisions (CLAUDE.md section 5, rules 2 and 3):
- We index top-level function definitions, class methods (C++), and static inline helpers.
- Macros (#define) are NOT functions and are not indexed.
- Forward declarations (no body) are skipped.
- The intra-file call map records callees resolved to symbols defined in the same file.
  Cross-file calls are discovered by the agent at runtime.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import structlog
import tree_sitter_c as tsc
import tree_sitter_cpp as tscpp
from tree_sitter import Language, Node, Parser

from scout.indexer.file_graph import FileGraph
from scout.indexer.repo_loader import RepoHandle

log = structlog.get_logger()

C_LANGUAGE = Language(tsc.language())
CPP_LANGUAGE = Language(tscpp.language())


@dataclass
class FunctionInfo:
    name: str
    signature: str
    start_line: int
    end_line: int
    body_text: str
    intra_file_callees: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FunctionInfo:
        return cls(**d)


@dataclass
class FileIndex:
    relpath: str
    language: str
    functions: list[FunctionInfo] = field(default_factory=list)

    def get_function(self, name: str) -> FunctionInfo | None:
        for fn in self.functions:
            if fn.name == name:
                return fn
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "relpath": self.relpath,
            "language": self.language,
            "functions": [f.to_dict() for f in self.functions],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FileIndex:
        return cls(
            relpath=d["relpath"],
            language=d["language"],
            functions=[FunctionInfo.from_dict(f) for f in d["functions"]],
        )


@dataclass
class RepoIndex:
    root: Path
    file_indexes: dict[str, FileIndex] = field(default_factory=dict)

    def get_function(self, relpath: str, name: str) -> FunctionInfo | None:
        fi = self.file_indexes.get(relpath)
        if fi is None:
            return None
        return fi.get_function(name)

    def save(self, out_dir: Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "functions.jsonl"
        with open(out_path, "w") as f:
            for fi in self.file_indexes.values():
                f.write(json.dumps(fi.to_dict()) + "\n")
        log.info("repo_index_saved", path=str(out_path), files=len(self.file_indexes))

    @classmethod
    def load(cls, root: Path, out_dir: Path) -> RepoIndex:
        idx = cls(root=root)
        path = out_dir / "functions.jsonl"
        with open(path) as f:
            for line in f:
                fi = FileIndex.from_dict(json.loads(line))
                idx.file_indexes[fi.relpath] = fi
        return idx


def _get_text(node: Node, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _get_line(node: Node) -> tuple[int, int]:
    return node.start_point[0] + 1, node.end_point[0] + 1


def _collect_call_names(node: Node, source: bytes) -> list[str]:
    """Walk a subtree and return all call_expression callee names."""
    names: list[str] = []
    queue = [node]
    while queue:
        cur = queue.pop()
        if cur.type == "call_expression":
            fn_node = cur.child_by_field_name("function")
            if fn_node is not None:
                name = _get_text(fn_node, source).strip()
                # Trim cast or dereference operators, keep simple identifiers
                if name.isidentifier():
                    names.append(name)
        queue.extend(cur.children)
    return names


def _extract_functions_c(tree_root: Node, source: bytes) -> list[FunctionInfo]:
    """Extract top-level function definitions from a C parse tree."""
    functions: list[FunctionInfo] = []
    defined_names: set[str] = set()

    for node in tree_root.children:
        if node.type != "function_definition":
            continue
        declarator = node.child_by_field_name("declarator")
        if declarator is None:
            continue
        # Walk into pointer declarators to find the actual function declarator
        while declarator is not None and declarator.type in (
            "pointer_declarator",
            "abstract_declarator",
        ):
            declarator = declarator.child_by_field_name("declarator")
        if declarator is None:
            continue
        name_node = declarator.child_by_field_name("declarator")
        if name_node is None:
            # For simple cases: declarator itself is an identifier
            if declarator.type == "identifier":
                name_node = declarator
            else:
                continue
        name = _get_text(name_node, source).strip()
        if not name or not name.isidentifier():
            continue
        body = node.child_by_field_name("body")
        if body is None:
            continue  # forward declaration, skip
        sig = _get_text(declarator, source).strip()
        start, end = _get_line(node)
        body_text = _get_text(node, source)
        callees = _collect_call_names(body, source)
        defined_names.add(name)
        functions.append(
            FunctionInfo(
                name=name,
                signature=sig,
                start_line=start,
                end_line=end,
                body_text=body_text,
                intra_file_callees=callees,
            )
        )

    # Filter callees to only intra-file symbols
    for fn in functions:
        fn.intra_file_callees = [c for c in fn.intra_file_callees if c in defined_names]

    return functions


def _extract_functions_cpp(tree_root: Node, source: bytes) -> list[FunctionInfo]:
    """Extract function definitions from a C++ parse tree, including class methods."""
    functions: list[FunctionInfo] = []
    defined_names: set[str] = set()

    def _process_function_def(node: Node, class_prefix: str = "") -> None:
        declarator = node.child_by_field_name("declarator")
        if declarator is None:
            return
        while declarator is not None and declarator.type in (
            "pointer_declarator",
            "reference_declarator",
            "abstract_declarator",
        ):
            declarator = declarator.child_by_field_name("declarator")
        if declarator is None:
            return
        name_node = declarator.child_by_field_name("declarator")
        if name_node is None:
            if declarator.type == "identifier":
                name_node = declarator
            else:
                return
        name_raw = _get_text(name_node, source).strip()
        name = f"{class_prefix}{name_raw}" if class_prefix else name_raw
        body = node.child_by_field_name("body")
        if body is None:
            return
        sig = _get_text(declarator, source).strip()
        start, end = _get_line(node)
        body_text = _get_text(node, source)
        callees = _collect_call_names(body, source)
        defined_names.add(name)
        functions.append(
            FunctionInfo(
                name=name,
                signature=sig,
                start_line=start,
                end_line=end,
                body_text=body_text,
                intra_file_callees=callees,
            )
        )

    def _walk(node: Node, class_prefix: str = "") -> None:
        for child in node.children:
            if child.type == "function_definition":
                _process_function_def(child, class_prefix)
            elif child.type == "template_declaration":
                for grandchild in child.children:
                    if grandchild.type == "function_definition":
                        _process_function_def(grandchild, class_prefix)
            elif child.type == "class_specifier":
                name_node = child.child_by_field_name("name")
                cls_name = _get_text(name_node, source).strip() + "::" if name_node else ""
                body_node = child.child_by_field_name("body")
                if body_node:
                    _walk(body_node, cls_name)
            elif child.type == "namespace_definition":
                body_node = child.child_by_field_name("body")
                if body_node:
                    _walk(body_node, class_prefix)

    _walk(tree_root)

    for fn in functions:
        fn.intra_file_callees = [c for c in fn.intra_file_callees if c in defined_names]

    return functions


def index_file(path: Path, language: str) -> FileIndex:
    """Parse one source file and return its FileIndex."""
    lang_obj = CPP_LANGUAGE if language == "cpp" else C_LANGUAGE
    parser = Parser(lang_obj)
    try:
        source = path.read_bytes()
    except OSError as e:
        log.warning("file_read_error", path=str(path), error=str(e))
        return FileIndex(relpath=str(path), language=language)

    tree = parser.parse(source)

    if language == "cpp":
        fns = _extract_functions_cpp(tree.root_node, source)
    else:
        fns = _extract_functions_c(tree.root_node, source)

    return FileIndex(relpath=str(path), language=language, functions=fns)


def index_repo(handle: RepoHandle, file_graph: FileGraph) -> RepoIndex:
    """Build a RepoIndex for all files in the file graph."""
    repo_index = RepoIndex(root=handle.root)
    cache_dir = handle.root / "_scout_index"

    for file_node in file_graph.nodes():
        abs_path = handle.root / file_node.relpath
        fi = index_file(abs_path, file_node.language)
        fi.relpath = file_node.relpath
        repo_index.file_indexes[file_node.relpath] = fi
        log.debug("indexed_file", path=file_node.relpath, functions=len(fi.functions))

    repo_index.save(cache_dir)
    total = sum(len(fi.functions) for fi in repo_index.file_indexes.values())
    log.info(
        "repo_index_built",
        files=len(repo_index.file_indexes),
        total_functions=total,
    )
    return repo_index
