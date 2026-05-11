"""Repository loader: given a local path or git URL + optional SHA, returns a stable RepoHandle.

Design decisions (not specified by the paper):
- Local paths are used as-is; we do NOT mutate the user's working tree.
- Remote URLs are shallow-cloned into data/repos_cache/{url_hash}/{sha}/.
- The language hint is derived by counting file extensions (.c vs .cpp families).
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Literal

import structlog
from pydantic import BaseModel

log = structlog.get_logger()

LANG_EXTENSIONS: dict[str, set[str]] = {
    "c": {".c", ".h"},
    "cpp": {".cc", ".cpp", ".cxx", ".hh", ".hpp"},
}


class RepoHandle(BaseModel):
    """Stable reference to a repo at a specific commit."""

    root: Path
    source: str
    commit_sha: str
    language_hint: Literal["c", "cpp", "c_cpp"]

    model_config = {"arbitrary_types_allowed": True}


def _detect_language(root: Path) -> Literal["c", "cpp", "c_cpp"]:
    c_count = 0
    cpp_count = 0
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in LANG_EXTENSIONS["c"]:
            c_count += 1
        elif ext in LANG_EXTENSIONS["cpp"]:
            cpp_count += 1
    if c_count == 0 and cpp_count == 0:
        return "c_cpp"
    if cpp_count == 0:
        return "c"
    if c_count == 0:
        return "cpp"
    return "c_cpp"


def _resolve_commit(root: Path, commit: str | None) -> str:
    if commit:
        return commit
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _url_hash(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def _clone_or_use_cache(url: str, commit: str | None, cache_dir: Path) -> Path:
    url_key = _url_hash(url)
    slot = commit or "HEAD"
    dest = cache_dir / url_key / slot
    if dest.exists() and (dest / ".git").exists():
        log.info("repo_cache_hit", dest=str(dest))
        return dest

    dest.mkdir(parents=True, exist_ok=True)
    log.info("cloning_repo", url=url, dest=str(dest))
    subprocess.run(
        ["git", "clone", "--filter=blob:none", "--no-tags", url, str(dest)],
        check=True,
    )
    if commit:
        subprocess.run(["git", "-C", str(dest), "checkout", commit], check=True)
    return dest


def load_repo(
    source: str,
    commit: str | None = None,
    cache_dir: Path = Path("data/repos_cache"),
) -> RepoHandle:
    """Return a RepoHandle for the given source (local path or git URL)."""
    is_local = not source.startswith(("http://", "https://", "git@", "git://"))

    if is_local:
        root = Path(source).resolve()
        if not root.exists():
            raise FileNotFoundError(f"Repository path not found: {root}")
        sha = _resolve_commit(root, commit) if (root / ".git").exists() else (commit or "local")
    else:
        root = _clone_or_use_cache(source, commit, cache_dir)
        sha = _resolve_commit(root, commit)

    lang = _detect_language(root)
    log.info("repo_loaded", root=str(root), sha=sha, lang=lang)
    return RepoHandle(root=root, source=source, commit_sha=sha, language_hint=lang)
