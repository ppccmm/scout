"""Typer CLI entry points for SCOUT."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from rich.console import Console

from scout import __version__

app = typer.Typer(name="scout", help="SCOUT: LLM-based C/C++ vulnerability analysis.")
console = Console()


@app.command()
def version() -> None:
    """Print the SCOUT version."""
    console.print(f"scout {__version__}")


@app.command()
def index(
    repo: Path = typer.Option(..., help="Path to the repository root or git URL"),
    commit: str | None = typer.Option(None, help="Git commit SHA to index"),
    config: Path | None = typer.Option(None, help="Path to YAML config file"),
) -> None:
    """Index a repository: build the file graph and function index."""
    from scout.config import load_config
    from scout.indexer.file_graph import build_file_graph
    from scout.indexer.function_index import index_repo
    from scout.indexer.repo_loader import load_repo

    cfg = load_config(config)
    console.print(f"[bold]Indexing[/bold] {repo} @ {commit or 'HEAD'}")

    handle = load_repo(str(repo), commit=commit, cache_dir=cfg.cache_dir)
    console.print(
        f"  root: {handle.root}  commit: {handle.commit_sha}  lang: {handle.language_hint}"
    )

    file_graph = build_file_graph(handle)
    console.print(
        f"  files: {len(list(file_graph.nodes()))}  edges: {file_graph.graph.number_of_edges()}"
    )

    repo_index = index_repo(handle, file_graph)
    total_fns = sum(len(fi.functions) for fi in repo_index.file_indexes.values())
    console.print(f"  functions indexed: {total_fns}")
    console.print("[green]Done.[/green]")


@app.command()
def run(
    repo: Path = typer.Option(..., help="Path to the repository root or git URL"),
    file: str = typer.Option(..., help="Relative path to the target source file"),
    function: str = typer.Option(..., help="Name of the target function"),
    backend: str = typer.Option("deepseek-v3", help="LLM backend name"),
    commit: str | None = typer.Option(None, help="Git commit SHA"),
    config: Path | None = typer.Option(None, help="Path to YAML config file"),
) -> None:
    """Run the SCOUT exploration loop on a target function."""
    from scout.agent.loop import ScoutTarget, run_scout
    from scout.backends import get_backend
    from scout.config import load_config
    from scout.indexer.file_graph import build_file_graph
    from scout.indexer.function_index import index_repo
    from scout.indexer.repo_loader import load_repo

    cfg = load_config(config, overrides={"backend": backend})
    console.print(f"[bold]SCOUT run[/bold] {repo}::{file}::{function} via {backend}")

    handle = load_repo(str(repo), commit=commit, cache_dir=cfg.cache_dir)
    file_graph = build_file_graph(handle)
    repo_index = index_repo(handle, file_graph)

    target = ScoutTarget(
        repo_handle=handle,
        file_relpath=file,
        function_name=function,
    )

    llm = get_backend(backend)
    result = asyncio.run(run_scout(target, repo_index, file_graph, llm, cfg))

    console.print(f"\n[bold]Verdict:[/bold] {result.label} ({result.confidence_score:.2f})")
    console.print(f"Rationale: {result.rationale}")
    console.print(
        f"Rounds: {result.total_rounds}  Tokens: {result.total_tokens}  Terminated by: {result.terminated_by}"
    )
    console.print(f"Trace: {result.trace_path}")
