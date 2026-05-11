# project_plan.md — SCOUT Reproduction

Phased plan for Claude Code. Each phase ends with a verifiable checkpoint. Do not skip ahead.

**Current focus**: phases M0 through M6 build the method on a small set of hand-picked C/C++ repos. The dataset phases (D1 onward) are deferred until the method works end to end.

Time estimates assume one Claude Code session of focused work per phase, with the user reviewing between phases.

---

## Phase M0 — Project bootstrap with uv

**Goal**: empty repo skeleton that runs `uv run scout --help`.

Steps:

1. `uv init --package scout-repro --python 3.11` from the parent directory. This creates `pyproject.toml`, `.python-version`, and the `src/` layout.
2. Add runtime deps:
   ```
   uv add tree-sitter "tree-sitter-c>=0.21" "tree-sitter-cpp>=0.22" \
          networkx pydantic "pydantic-settings" \
          httpx anthropic openai \
          structlog pyyaml typer rich
   ```
3. Add dev deps:
   ```
   uv add --dev pytest pytest-asyncio pytest-cov ruff pyright
   ```
4. Create the folder skeleton from CLAUDE.md section 3. Every package has `__init__.py`, every module has a docstring and a `# TODO(phaseN)` marker when it is still a stub.
5. Add a Typer CLI in `src/scout/cli.py` with stub subcommands: `index`, `run`, `version`. (`eval` and `ablate` come in later phases.)
6. Add `pyproject.toml` entry point:
   ```toml
   [project.scripts]
   scout = "scout.cli:app"
   ```
7. Add `.gitignore` covering `data/`, `results/`, `.venv/`, `__pycache__/`, `.env`.
8. Add `.env.example` listing `DEEPSEEK_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`.
9. Configure `ruff` and `pyright` blocks in `pyproject.toml`. Line length 100. No em-dashes rule documented in the README contributor section.
10. Minimal `README.md` with quickstart: `uv sync`, `uv run scout --help`.

**Checkpoint**:
- `uv sync` succeeds on a fresh checkout.
- `uv run scout --help` prints the three subcommands.
- `uv run pytest` reports 0 tests collected, 0 failures.
- `uv run ruff check src tests` passes.

---

## Phase M1 — Repository loader

**Goal**: given a git URL or local path plus an optional commit SHA, produce a stable local working tree on disk.

Steps:

1. `src/scout/indexer/repo_loader.py`:
   - `load_repo(source, commit=None) -> RepoHandle`: if source is a local path, return as-is at the given commit (use `git -C <path> checkout <sha>` in a worktree, do not mutate the user's branch). If source is a URL, clone shallow into `data/repos_cache/{sha256(url)}/{sha or HEAD}/`.
   - Cache by `(url_hash, sha)`. Skip clone if cached and HEAD matches.
   - Use `--no-tags --filter=blob:none` for partial clone where supported.
2. `RepoHandle` (pydantic): `root: Path`, `source: str`, `commit_sha: str`, `language_hint: Literal["c", "cpp", "c_cpp"]`. The hint is derived by counting file extensions.
3. `tests/test_repo_loader.py`:
   - Loads a local fixture path under `tests/fixtures/mini_repo/` and returns a valid handle.
   - Re-loading the same source twice does not re-clone (introspect filesystem mtime).
4. Build the `tests/fixtures/mini_repo/` C project for use in later phases:
   ```
   mini_repo/
   ├── src/
   │   ├── main.c          # calls parse_header() from header.c
   │   ├── header.c        # defines parse_header(), reads a length, calls copy_payload()
   │   ├── header.h
   │   ├── util.c          # defines copy_payload() with an obvious unchecked memcpy
   │   └── util.h
   └── include/
       └── common.h        # included by main.c and util.c
   ```
   Include one realistic-looking buffer overflow as the "vulnerable" target, plus one safe sibling function.

**Checkpoint**: `uv run scout index --repo tests/fixtures/mini_repo` returns a handle without errors (indexing itself comes in M2). Tests pass.

---

## Phase M2 — File-level dependency graph

**Goal**: a `networkx.DiGraph` over the repo's source files, with edges from `#include "..."` resolution.

Steps:

1. `src/scout/indexer/file_graph.py`:
   - `build_file_graph(handle: RepoHandle) -> FileGraph` walks the repo, picks files with extensions `{c, h, cc, cpp, cxx, hpp, hh}`.
   - For each file, tree-sitter parses the C or C++ grammar and extracts every `preproc_include` node.
   - Resolves quoted includes per CLAUDE.md section 5 rule 1. Angle-bracket includes are dropped.
   - Adds an edge `u -> v` whenever `u` includes a header `v`.
2. `FileGraph` API:
   - `.nodes() -> list[FileNode]` with each node carrying `relpath`, `language`, `size_bytes`.
   - `.subgraph_khop(center: FileNode, k: int) -> FileGraph`: undirected k-hop BFS, returns a new `FileGraph`. Undirected because the paper says "a file that imports from v_t may be just as relevant".
   - `.summary(max_files: int = 50) -> str`: textual summary used as part of the LLM prompt.
   - `.to_json(path)` and `.from_json(path)` for persistence under `{cache_dir}/_scout_index/`.
3. `tests/test_file_graph.py` on `mini_repo`:
   - Exactly 6 files indexed (5 sources plus 1 header in include/).
   - `main.c` has an edge to `header.h`. `header.c` has an edge to `header.h`. `util.c` has an edge to `util.h` and `common.h`.
   - 1-hop subgraph centered on `util.c` contains `util.c`, `util.h`, `common.h`, and (because of the undirected hop) `main.c` via the common header chain only if reachable. Be explicit in the test.
   - Ambiguous includes: add a test case with two files named `config.h` in different directories, assert the resolver picks the closest by path distance and logs a warning.

**Checkpoint**: graph for `mini_repo` matches the expected structure. Test suite green.

---

## Phase M3 — Function-level index

**Goal**: for every file, a list of functions with line ranges and an intra-file call map.

Steps:

1. `src/scout/indexer/function_index.py`:
   - `index_file(path: Path, language: str) -> FileIndex` parses with tree-sitter and walks `function_definition` nodes.
   - For each function: `name`, `signature` (text of the declarator), `start_line`, `end_line`, `body_text`, `intra_file_callees: list[str]`.
   - For C++, also walk `template_declaration -> function_definition` and `class_specifier -> field_declaration_list -> function_definition`. Class methods are recorded as `ClassName::method`.
   - Macros are skipped (`#define`-only definitions). Forward declarations (`function_declarator` without a body) are skipped.
2. `index_repo(handle, file_graph) -> RepoIndex`:
   - Builds `FileIndex` for every file in the graph.
   - Persists to `{cache_dir}/_scout_index/functions.jsonl`, one file's index per line.
3. CLI: `uv run scout index --repo <path>` produces both layers and prints a summary (files, edges, functions, time).
4. `tests/test_function_index.py` on `mini_repo`:
   - `util.c` indexes `copy_payload` with the right line range.
   - The intra-file call map in `header.c` records that `parse_header` calls `read_u32` (assuming we add such a helper to the fixture).
   - Forward declarations in `util.h` do not appear as functions in the index for that header.

**Checkpoint**: `uv run scout index --repo tests/fixtures/mini_repo` writes a `_scout_index/` directory and prints sane counts. Tests pass.

---

## Phase M4 — Actions, prompts, parser

**Goal**: the four actions are defined, parsed reliably, and the prompt suite is committed. No LLM call yet.

Steps:

1. `src/scout/agent/actions.py`:
   - Pydantic models:
     - `ViewIndex(file: str)`
     - `ViewFunction(file: str, symbol: str)`
     - `ExpandSubgraph()`
     - `Verdict(label: Literal["vulnerable", "not_vulnerable"], confidence: Literal["very_low", "low", "medium", "high", "very_high"], rationale: str)`
   - A discriminated union `Action` over the four. The discriminator field is `action`.
   - `Action.json_schema()` classmethod produces the schema string embedded in the system prompt.
2. `src/scout/agent/parser.py`:
   - `parse_action(raw: str) -> Action` strips ```json fences, extracts the first balanced JSON object, validates against the union, raises `ActionParseError` with `raw` attached on any failure.
   - Handles: clean JSON, JSON in fenced block, JSON with prose preamble, multiple JSON blocks (take first), trailing commas (best effort), single-quoted JSON (best effort).
3. `src/scout/agent/prompts/`: write five prompt files with version suffix `_v1.md`:
   - `system_v1.md`: role, two-layer architecture description, action JSON schema, output format requirement, audit-trail expectation. The system prompt is static across rounds.
   - `action_select_v1.md`: per-round user message template, includes placeholders for the target function code, the current subgraph summary, the function-level index of the target file, and the accumulated observations. Asks for the next action.
   - `verdict_v1.md`: invoked when the agent emits VERDICT; this is for re-prompting to demand structured fields if the original Verdict was malformed. In the common case the agent emits a valid Verdict directly.
   - `retry_v1.md`: re-prompt template after a parse failure. Echoes the malformed output back and asks for valid JSON.
   - `forced_verdict_v1.md`: invoked at round T or when retries are exhausted. Asks for label + confidence + rationale on the existing context.
4. Each prompt file has a YAML header documenting its inputs and version, parsed by `prompts/__init__.py` into a `Prompt` dataclass.
5. `tests/test_action_parser.py`: feed 20-plus hand-crafted LLM-style outputs (good, malformed JSON, wrapped in fences, with prose preamble, with two JSON blocks, with single quotes, with trailing commas, completely empty, JSON of the wrong shape). Verify behavior of each.

**Checkpoint**: parser test suite green. Each prompt file renders correctly via Jinja-style substitution. No LLM is called yet.

---

## Phase M5 — LLM backends

**Goal**: a single async `complete()` interface, with at least DeepSeek-V3 and Claude working end to end.

Steps:

1. `src/scout/backends/base.py`:
   ```python
   class LLMBackend(Protocol):
       name: str
       async def complete(
           self,
           messages: list[Message],
           temperature: float = 0.0,
           max_tokens: int = 4096,
       ) -> CompletionResult: ...
   ```
   `CompletionResult` carries `text`, `tokens_in`, `tokens_out`, `latency_ms`, `raw_response_id`.
2. `src/scout/backends/deepseek.py`: DeepSeek API client via the OpenAI-compatible endpoint. Reads `DEEPSEEK_API_KEY`. Basic exponential-backoff retry on 5xx and 429.
3. `src/scout/backends/anthropic.py`: Claude 3.5 Sonnet (model id from config, default `claude-3-5-sonnet-latest`). Uses the official `anthropic` SDK.
4. `src/scout/backends/openai_compat.py`: GPT-4o via the official `openai` SDK.
5. `src/scout/backends/qwen.py`: stub raising `NotImplementedError("phase M-cross")`.
6. `src/scout/backends/__init__.py` exposes a `get_backend(name)` factory.
7. Each backend module has a `__main__` block:
   ```
   uv run python -m scout.backends.deepseek
   ```
   does a one-shot health check ("Say OK"), prints token usage and latency.
8. `tests/test_backends.py`:
   - Pure-logic tests only. Use a recorded fixture under `tests/fixtures/responses/` for parser-side tests. Mark live API tests with `@pytest.mark.live` and skip by default.

**Checkpoint**:
- `uv run python -m scout.backends.deepseek` returns OK with API key set.
- `uv run python -m scout.backends.anthropic` returns OK with API key set.
- Pyright passes on all backend modules.

---

## Phase M6 — The exploration loop

**Goal**: Algorithm 1 from the paper, end to end on `mini_repo`, producing one verdict and a complete trace.

Steps:

1. `src/scout/agent/context.py`:
   - `AccumulatedContext`: holds the target function source, the current subgraph summary, the function-level index of the target file, and an ordered list of past observations.
   - `render_user_message(prompt_template)` returns the per-round user content.
   - Truncation rules per CLAUDE.md section 5 rule 7.
2. `src/scout/agent/tracer.py`:
   - `Tracer(out_path)` opens a JSONL file and writes one line per round: `{round, action, args, observation_summary, tokens_in, tokens_out, latency_ms, raw_response_id}`.
   - On exit, writes a final summary line with the verdict, total tokens, total latency.
3. `src/scout/agent/loop.py`:
   - `async def run_scout(target, repo_index, backend, config) -> ScoutResult` implements Algorithm 1 literally.
   - Initial state: build the k0-hop subgraph centered on the target file, assemble initial `AccumulatedContext`.
   - Loop:
     1. Render the system message and the per-round user message.
     2. Call `backend.complete()`.
     3. Parse the response. On parse failure, apply the retry policy (M4 rule 2 plus CLAUDE.md section 5 rule 5).
     4. Dispatch the action:
        - `VIEW_INDEX(v)`: if `v` not in current subgraph and `k < kmax`, expand by 1 hop first. If still not reachable, return `unreachable`. Else append the index to context.
        - `VIEW_FUNCTION(v, s)`: same boundary check. Pull the function body from `RepoIndex`, truncate, append.
        - `EXPAND_SUBGRAPH`: if `k < kmax`, k += 1 and rebuild subgraph. Append the new summary.
        - `VERDICT(...)`: terminate the loop, return the result.
     5. Increment t. If t == T, issue the forced-verdict prompt and exit.
   - Returns `ScoutResult{label, confidence_score, rationale, trace_path, total_rounds, total_tokens, terminated_by: "voluntary" | "forced" | "retry_exhausted"}`.
4. CLI: `uv run scout run --repo <path> --file <relpath> --function <name> --backend deepseek-v3 --config configs/default.yaml`. Prints the verdict and the trace path.
5. `tests/test_loop_termination.py`:
   - Use a `FakeBackend` that emits a scripted sequence of actions (no real LLM).
   - Test 1: backend emits VERDICT on round 1. Loop terminates with `voluntary`.
   - Test 2: backend never emits VERDICT, only VIEW_FUNCTION. Loop terminates with `forced` after T rounds.
   - Test 3: backend emits unparseable text 3 times, then VERDICT. Verify retry counter, verify final result.
   - Test 4: backend requests a file outside the initial subgraph. Verify k is incremented, file becomes reachable, the action succeeds on the same round.
   - Test 5: backend requests a file that does not exist in the repo at all. Verify `unreachable` observation is returned and the agent gets another turn.
6. End-to-end smoke test: write a `tests/test_smoke.py` marked `@pytest.mark.live` that runs `mini_repo`'s vulnerable function against the real DeepSeek backend and asserts the trace JSONL has at least one round and a terminal Verdict. Skipped in CI unless `SCOUT_LIVE=1`.

**Checkpoint**:
- All unit tests (non-live) pass.
- `SCOUT_LIVE=1 uv run pytest -m live` passes with DeepSeek key set.
- Manually running `uv run scout run --repo tests/fixtures/mini_repo --file src/util.c --function copy_payload --backend deepseek-v3` produces:
  - A verdict on stdout.
  - A JSONL trace under `results/traces/`.
  - At least one VIEW_INDEX or VIEW_FUNCTION action in the trace (proving the agent actually explored).

**This is the end of method-construction milestone.** The remaining phases are about evaluation.

---

## Phase M7 — Hardening and real-world test bed (optional before dataset)

**Goal**: confirm the method works on a real C/C++ codebase larger than `mini_repo`. Still no benchmark, just a sanity check.

Steps:

1. Pick 3 to 5 real public repos with known CVEs (libpng, openssl historical commits, libxml2). The user supplies the list.
2. For each: clone at the vulnerable commit and the fixing commit, run SCOUT on the affected function in both, and inspect the traces by hand.
3. Document any indexer crashes, prompt brittleness, or unreachable spirals under `notes/realworld_findings.md`.
4. Patch the indexer or prompts as needed. Cap at 2 prompt revisions per CLAUDE.md operating rules.

**Checkpoint**: a one-page `notes/realworld_findings.md` summarizing how SCOUT behaved on these manually picked samples, with example traces linked.

---

## Phase D1 onward — Dataset integration (deferred)

These phases are stubbed for now. Pick them up only after M0 through M6 are green and M7 (if attempted) shows the method handles real repos.

- **D1 PrimeVul ingestion**: 435 vulnerable / patched pairs, with commit URLs. Hugging Face dataset, schema validation.
- **D2 Eval runner**: asyncio orchestrator, resumable, writes summary CSV plus predictions JSONL.
- **D3 Metrics**: P-C, VP-S, FPR, FNR, AUC.
- **D4 First reproduction attempt**: full DeepSeek run, write `results/REPORT.md` with the delta vs the paper.
- **D5 Same-backbone control study** (Table 5).
- **D6 Ablations** (Table 2).
- **D7 Cross-backbone study** (Table 6).
- **D8 Trace analysis** (Tables 3, 4, Figure 3).
- **D9 Cost report** (Table 7).
- **D10 Final reproduction report and packaging**.

Details of each will be filled in when we reach that phase.

---

## Cross-cutting risks (relevant even in method phase)

- **Tree-sitter grammar drift**: pin exact versions. C++ parsing in particular is sensitive to template-heavy code. If a real-world repo breaks the parser, file an issue under `notes/parser_issues.md` and skip the file rather than crashing.
- **API rate limits**: the method phase only runs 1 to 10 samples by hand, so this is not a real risk yet. But put exponential backoff in `backends/` from day one.
- **Non-determinism at temperature 0**: some backends are not fully deterministic. The method phase only requires that the loop runs, not that the verdict is stable.
- **Prompt brittleness**: do not over-engineer the prompts before having the dataset to measure against. M4 ships v1 prompts and we stop touching them until D4.
- **No em-dashes**: applies to all generated documentation and code comments. Use commas, parentheses, or rephrase.