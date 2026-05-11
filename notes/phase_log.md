# Phase Log

Records of each phase's test results, key decisions, and checkpoint outcomes.

---

## M0: Project Bootstrap (2026-05-10)

**Status**: PASSED

**Checkpoints**:
- `uv sync` installs cleanly
- `uv run scout --help` prints 3 subcommands (version, index, run)
- `uv run pytest -m "not live"` reports 60 passed, 0 failed
- `uv run ruff check src tests` passes
- `uv run pyright src/scout` passes (0 errors)

**Key decisions**:
- Package name is `scout` (not `scout_repro`) mounted at `src/scout`
- Hatchling is the build backend; needed `packages = ["src/scout"]` in pyproject.toml
- OpenAI backend uses a `"sk-placeholder"` key at init time to avoid SDK error without a real key
- Used `cast(Any, ...)` for Anthropic and OpenAI messages to satisfy pyright in basic mode

---

## M1: Repository Loader (2026-05-10)

**Status**: PASSED (part of M0 batch build)

**Checkpoints**:
- `load_repo()` works on local paths without a .git directory
- `RepoHandle` pydantic model with language hint detection works
- `uv run scout index --repo tests/fixtures/mini_repo` executes without errors

**Key decisions**:
- Local paths without .git get `commit_sha="local"` as placeholder
- Language detection counts .c/.h vs .cc/.cpp/.cxx/.hh/.hpp extensions

---

## M2: File-Level Dependency Graph (2026-05-10)

**Status**: PASSED

**Checkpoints**:
- 6 files indexed for mini_repo (5 sources + 1 header in include/)
- main.c -> header.h edge confirmed
- header.c -> header.h edge confirmed
- util.c -> util.h and common.h edges confirmed
- 1-hop subgraph of util.c contains util.c, util.h, common.h
- k=0 subgraph contains only the center node
- Ambiguous include resolution test: picks lex-first by path distance and logs warning
- JSON persistence round-trips correctly

---

## M3: Function-Level Index (2026-05-10)

**Status**: PASSED

**Checkpoints**:
- util.c: indexes copy_payload and safe_strlen with correct line ranges
- header.c: parse_header intra-file callees include read_u32 (same file)
- util.h: forward declarations produce no function entries
- repo_index saves and loads from JSONL correctly
- Total of 5 functions indexed across mini_repo (main, read_u32, parse_header, copy_payload, safe_strlen)

---

## M4: Actions, Prompts, Parser (2026-05-10)

**Status**: PASSED

**Checkpoints**:
- 25 action parser tests all pass (good JSON, malformed, fenced, preamble, trailing commas, single quotes, multiple blocks, empty, wrong shape, invalid label/confidence)
- 7 context builder tests pass
- 5 prompt templates written under agent/prompts/ with YAML front matter
- Prompt rendering via {{placeholder}} substitution verified

**Key decisions**:
- Used `Annotated[Union[...], Field(discriminator="action")]` for the action discriminated union
- Parser tries up to 4 cleaning strategies per candidate (raw, trailing comma strip, single-quote fix, both)
- Candidates are extracted in priority order: fenced blocks first, then balanced brace groups, then raw string

---

## M5: LLM Backends (2026-05-10)

**Status**: PASSED (offline tests)

**Checkpoints**:
- All 7 non-live backend tests pass
- DeepSeek, Anthropic, OpenAI backends can be instantiated without API keys
- Qwen stub raises NotImplementedError as expected
- `get_backend()` factory dispatches correctly
- Pyright passes on all backend modules (0 errors)

**Key decisions**:
- Used `cast(Any, ...)` for message dicts to avoid pyright strict mode failures on third-party SDK types
- Used `isinstance(block, TextBlock)` for Anthropic response parsing to satisfy pyright
- OpenAI backend uses `"sk-placeholder"` when no key is set (avoids SDK init error in tests)
- Live health check tests are marked `@pytest.mark.live` and skipped by default

---

## M6: Exploration Loop (2026-05-10)

**Status**: PASSED (offline tests)

**Checkpoints**:
- test_voluntary_verdict_round_1: PASSED
- test_forced_verdict_after_budget_exhausted: PASSED
- test_retry_then_verdict: PASSED
- test_view_function_outside_subgraph_expands_k: PASSED
- test_unreachable_file_observation: PASSED
- `uv run scout index --repo tests/fixtures/mini_repo` writes _scout_index/ and prints sane counts
- `uv run ruff check src tests` clean
- `uv run pyright src/scout` 0 errors
- 60/60 non-live tests pass

**Live test**: Requires DEEPSEEK_API_KEY or ANTHROPIC_API_KEY. Run with `SCOUT_LIVE=1 uv run pytest -m live`.

**Key decisions**:
- Loop uses a `result` variable from the last `backend.complete()` call for tracer fields; tracked across retry attempts
- When parse retries are exhausted, a separate forced-verdict call is made
- k expansion happens lazily: only when the requested file is not in the current subgraph
- Unreachable files return a structured JSON-like observation string; the agent gets another turn
