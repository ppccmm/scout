# CLAUDE.md — SCOUT Reproduction Project

This file gives Claude Code the context, conventions, and operating rules for reproducing the SCOUT paper (Gao et al., IEEE Access submission). Read this before touching any code.

---

## 1. Project goal

Reproduce the SCOUT framework end to end from the paper text alone (no official repo is accessible).

**Current focus**: build the method (indexer + agent loop + actions + prompts + backends) and validate it on a small set of hand-picked C/C++ repositories. PrimeVul integration and the full 435-pair evaluation are deferred to a later phase.

Eventually we want to land near the paper's headline numbers under DeepSeek-V3, temperature 0:

| Metric | Reported |
|---|---|
| Accuracy | 57.93% |
| FPR | 41.84% |
| FNR | 42.30% |
| P-C | 108 / 435 |
| VP-S | 69 |
| AUC | 0.611 |

But right now success means: given any C/C++ function in any cloneable repo, SCOUT can index the repo, run the agent loop, and emit a structured verdict with a trace. Numbers come later.

---

## 2. What SCOUT actually is (one paragraph)

A single LLM agent is given one target function and a small initial view of its repository. The agent can call four tools in a loop: `VIEW_INDEX(file)` returns a tree-sitter generated list of functions in that file, `VIEW_FUNCTION(file, symbol)` returns the source of one function, `EXPAND_SUBGRAPH` increases the BFS hop radius from the target file by one, and `VERDICT(label, rationale)` ends the loop. There is a file-level dependency graph built from `#include` resolution and a function-level index built from tree-sitter. The agent terminates voluntarily via VERDICT, or involuntarily after T rounds or kmax hops at which point a forced-verdict prompt is issued. That is the whole method.

There is no training, no fine-tuning, no CPG, no RAG database. Everything is inference-time.

---

## 3. Repository layout

```
scout-repro/
├── CLAUDE.md                    # this file
├── project_plan.md              # phased implementation plan
├── README.md                    # for humans
├── pyproject.toml               # uv-managed, Python 3.11+
├── uv.lock                      # committed
├── .python-version              # 3.11
├── configs/
│   ├── default.yaml             # k0=1, kmax=10, T=20, temp=0
│   └── ablations/               # one yaml per ablation variant (later phase)
├── src/scout/
│   ├── __init__.py
│   ├── cli.py                   # Typer entry points
│   ├── config.py                # pydantic Settings + YAML loader
│   ├── indexer/
│   │   ├── __init__.py
│   │   ├── file_graph.py        # #include resolution -> directed graph
│   │   ├── function_index.py    # tree-sitter -> per-file index + intra-file call map
│   │   └── repo_loader.py       # git clone @ commit, cache by (repo, sha)
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── actions.py           # four action dataclasses + JSON schema
│   │   ├── parser.py            # robust JSON parser + retry logic
│   │   ├── context.py           # accumulated-context builder + per-round prompt assembly
│   │   ├── tracer.py            # JSONL trace writer
│   │   ├── prompts/             # system, action_select, verdict, retry, forced_verdict
│   │   └── loop.py              # Algorithm 1 from the paper
│   ├── backends/
│   │   ├── __init__.py
│   │   ├── base.py              # LLM client interface
│   │   ├── deepseek.py
│   │   ├── anthropic.py         # Claude 3.5 Sonnet (and similar)
│   │   ├── openai_compat.py     # GPT-4o
│   │   └── qwen.py              # stub until cross-backbone phase
│   └── eval/                    # populated in the dataset phase, not now
│       └── __init__.py
├── data/                        # gitignored
│   └── repos_cache/             # cloned repos at specific SHAs
├── results/                     # gitignored
│   └── traces/                  # per-sample JSONL exploration traces
└── tests/
    ├── __init__.py
    ├── fixtures/
    │   └── mini_repo/           # tiny C project for indexer tests
    ├── test_file_graph.py
    ├── test_function_index.py
    ├── test_action_parser.py
    ├── test_context_builder.py
    └── test_loop_termination.py
```

---

## 4. Tech stack and conventions

- **Python**: 3.11 pinned in `.python-version`. Managed exclusively by `uv`.
- **Package management**: `uv add` to add deps, `uv sync` to install, `uv run` to execute. Never call `pip`, never call bare `python`. The `uv.lock` file is committed.
- **Parsing**: `tree-sitter` plus `tree-sitter-c` and `tree-sitter-cpp`. Pin grammar versions in pyproject.
- **Graph**: `networkx` for the file-level graph. Small enough.
- **LLM I/O**: each backend implements a single async `complete(messages, temperature, max_tokens) -> CompletionResult`. No streaming for now. We log raw text per round.
- **Concurrency**: `asyncio` with a per-backend semaphore. Not needed in the method-construction phase (single-sample runs).
- **Storage**: every exploration trace is one JSONL file under `results/traces/{run_id}/{sample_id}.jsonl`. One round per line. Trace fields: `round`, `action`, `args`, `observation_summary`, `tokens_in`, `tokens_out`, `latency_ms`. The trace IS the audit log the paper promises.
- **Determinism**: temperature 0 everywhere, fixed git SHA per sample, snapshot every prompt template under `agent/prompts/` with a version suffix in the filename (`_v1.md`).
- **Logging**: `structlog` to JSON. Never print to stdout from library code; the CLI layer prints.
- **Style**: format with `ruff format`, lint with `ruff check`. Type-check with `pyright` in basic mode. Tests with `pytest`.
- **Secrets**: API keys come from environment variables only (`DEEPSEEK_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`). Never commit a `.env`. Provide `.env.example`.

---

## 5. Things the paper does NOT specify clearly — decisions we make

Claude Code should follow these defaults unless the user overrides them. Each decision should be referenced in the relevant module's docstring so future readers know it is a choice, not a fact from the paper.

1. **#include resolution**: conservative resolver. For each `#include "foo.h"` we look for `foo.h` under the same directory, then under any directory passed via `-I` flags inferred from the build system if available, otherwise we search the whole repo for a basename match and take the closest by path distance. Ambiguous matches log a warning and pick the lexicographically first. `#include <...>` (angle brackets) is treated as external and excluded, per the paper.

2. **Function-level index granularity**: we index top-level function definitions, class methods (for `.cpp` / `.cc` / `.cxx`), and static inline helpers. Macros are NOT functions and are not indexed. Forward declarations are skipped.

3. **Intra-file call map**: walk the tree-sitter call_expression nodes, resolve the callee to a symbol defined in the same file when possible. Cross-file calls are not recorded here; the agent discovers them by reading the function body.

4. **5-point confidence**: VERDICT prompt asks the agent to emit `confidence: {very_low, low, medium, high, very_high}` alongside the label. We map to 0.1 / 0.3 / 0.5 / 0.7 / 0.9. This is the only score we use for AUC.

5. **Retry policy**: if JSON parsing fails, re-prompt up to 3 times with the literal output and a formatting reminder. After 3 failures, force-verdict with the context so far. Log every retry.

6. **Round budget exhaustion**: when t == T, we issue the forced-verdict prompt (separate template) with all accumulated context. The forced verdict still uses the same confidence-scoring schema.

7. **Token budget per round**: cap each `VIEW_FUNCTION` observation at 4000 tokens. If a function body exceeds this, truncate and append `[... TRUNCATED, N more lines ...]`. Cap each `VIEW_INDEX` observation at 200 entries (rare in practice).

8. **What counts as "directly called" for the static-context baseline**: the union of (a) callees resolved by the intra-file call map within the target function, and (b) callees whose name appears as a token in the target function body and resolves to some symbol in the k0-hop subgraph. This is the static one-shot dump used in the same-backbone control. Implement later, in the ablation phase.

9. **Unreachable cleanup**: if a VIEW_INDEX or VIEW_FUNCTION targets a file not present in the indexed graph, return a structured `{type: "unreachable", requested: "..."}` observation. The agent can redirect or commit. This is part of the method, not the dataset layer.

---

## 6. Operating rules for Claude Code

- **Always read `project_plan.md` first** at the start of a session to know what phase we are in.
- **Always run tests** after a non-trivial change: `uv run pytest -x`.
- **Never invent results**. If a run is incomplete, say so.
- **No mock data in committed code**. If you stub a function during development, mark it `# TODO(stub)` and add a failing test.
- **One feature per PR-sized commit**. Commit message format: `phase{N}: {what}` where N matches the plan phase.
- **Never call an LLM from a unit test**. Use recorded fixtures in `tests/fixtures/`.
- **When in doubt about a paper detail**, search the paper text first, then check section 5 above for our default, then ASK the user before improvising.
- **Do not use em-dashes in any generated documentation or code comments**.
- **uv only**. `uv add`, `uv sync`, `uv run`. Never `pip`, never bare `python`.
- **Dataset code does not exist yet**. If something needs PrimeVul samples to test, fabricate a minimal C/C++ fixture under `tests/fixtures/` or pick one real public repo by hand. Do not add `eval/primevul.py` until the dataset phase.

---

## 7. Definition of "done" for the current scope (method only)

The method-construction milestone is complete when ALL of the following hold:

1. `uv sync` on a fresh checkout installs everything.
2. `uv run scout index --repo <path> --commit <sha>` produces a file graph and a function index on disk.
3. `uv run scout run --repo <path> --commit <sha> --file <path> --function <name> --backend deepseek-v3` runs the full SCOUT loop against a real target function and writes a trace JSONL with at least one round and a final VERDICT.
4. The same command with `--backend claude-3-5-sonnet` and `--backend gpt-4o` also works (assuming the right API key).
5. All unit tests pass: file graph, function index, action parser, context builder, loop termination.
6. The agent demonstrably uses all four actions on at least one real sample. We verify this by inspecting the trace.

Dataset integration, ablations, and headline numbers come in later phases tracked in `project_plan.md`.

---

## 8. Out of scope for now

- PrimeVul ingestion and the 435-pair test split.
- Ablations (Table 2), same-backbone control (Table 5), cross-backbone (Table 6), trace analysis (Tables 3 and 4), cost report (Table 7).
- Java and Python language support.
- A web UI.
- Distributed indexing.
- Beating the paper or any leaderboard climbing.

These are tracked in `project_plan.md` and will be picked up after the method is stable.