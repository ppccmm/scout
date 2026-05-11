# SCOUT

Reproduction of the **SCOUT** vulnerability-detection framework (Gao et al., IEEE Access).

SCOUT drives a single LLM as an autonomous agent over a C/C++ repository. Given one target
function, the agent explores the codebase step by step -- reading indices, retrieving function
bodies, and expanding its view -- until it has enough evidence to emit a structured verdict
(`vulnerable` / `not_vulnerable`) with a confidence score and a rationale.

---

## How it works

SCOUT builds two layers of repository knowledge at index time:

1. **File graph** -- a directed graph of `#include` edges between source files, built with
   tree-sitter.
2. **Function index** -- for every file, a list of functions with line ranges and an
   intra-file call map.

At analysis time an LLM agent receives the target function and can call exactly **four actions**
per round:

| Action | Description |
|---|---|
| `VIEW_INDEX(file)` | List all functions defined in a file |
| `VIEW_FUNCTION(file, symbol)` | Retrieve the full source of one function |
| `EXPAND_SUBGRAPH` | Increase the BFS hop radius by 1, adding more adjacent files |
| `VERDICT(label, confidence, rationale)` | Terminate and emit the final verdict |

The agent loops until it emits `VERDICT` voluntarily, or until the round budget `T` is
exhausted (at which point a forced-verdict prompt is issued). Every round is logged to a JSONL
trace file.

---

## Installation

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11.

```bash
git clone https://github.com/ppccmm/scout.git
cd scout
uv sync
```

Verify:

```bash
uv run scout --help
```

```
 Usage: scout [OPTIONS] COMMAND [ARGS]...

 SCOUT: LLM-based C/C++ vulnerability analysis.

 Options:
   --install-completion   Install completion for the current shell.
   --show-completion      Show completion for the current shell.
   --help                 Show this message and exit.

 Commands:
   version   Print the SCOUT version.
   index     Index a repository: build the file graph and function index.
   run       Run the SCOUT exploration loop on a target function.
```

Set your API key for the backend you want to use:

```bash
export DEEPSEEK_API_KEY=sk-...
# or
export ANTHROPIC_API_KEY=sk-ant-...
# or
export OPENAI_API_KEY=sk-...
```

---

## Stage 1: Index a repository

```bash
uv run scout index --repo /path/to/repo --commit <sha>
```

This builds the file graph and function index, and writes them under
`<repo>/_scout_index/functions.jsonl`.

**Example** (using the built-in test fixture):

```bash
uv run scout index --repo tests/fixtures/mini_repo
```

```
Indexing tests/fixtures/mini_repo @ HEAD
  root: .../tests/fixtures/mini_repo  commit: local  lang: c
  files: 6  edges: 6
  functions indexed: 5
Done.
```

**What the index contains** -- each line of `_scout_index/functions.jsonl` is one file:

```json
{
  "relpath": "src/util.c",
  "language": "c",
  "functions": [
    {
      "name": "copy_payload",
      "signature": "copy_payload(char *dst, size_t dst_size, const char *src, size_t src_len)",
      "start_line": 9,
      "end_line": 15,
      "body_text": "int copy_payload(...) {\n    memcpy(dst, src, src_len);\n    ...\n}",
      "intra_file_callees": []
    },
    {
      "name": "safe_strlen",
      "signature": "safe_strlen(const char *s, size_t max_len)",
      "start_line": 20,
      "end_line": 27,
      "body_text": "size_t safe_strlen(...) { ... }",
      "intra_file_callees": []
    }
  ]
}
```

---

## Stage 2: Run the agent

```bash
uv run scout run \
  --repo /path/to/repo \
  --file src/util.c \
  --function copy_payload \
  --backend deepseek-v3
```

Available backends: `deepseek-v3`, `claude-3-5-sonnet`, `gpt-4o`.

**Example output:**

```
SCOUT run tests/fixtures/mini_repo::src/util.c::copy_payload via deepseek-v3

Verdict:    vulnerable (0.90)
Rationale:  copy_payload calls memcpy(dst, src, src_len) without checking that src_len
            is within dst_size. An attacker who controls the length field in the packet
            header (parsed by parse_header) can supply an arbitrarily large value,
            overflowing the fixed-size pkt.data buffer on the caller's stack.
Rounds: 4   Tokens: 3821   Terminated by: voluntary
Trace:  results/traces/a3f1c9e2/copy_payload.jsonl
```

The agent typically explores like this before deciding:

| Round | Action | What it looked at |
|---|---|---|
| 1 | `VIEW_FUNCTION` | `src/util.c :: copy_payload` -- saw the bare `memcpy` |
| 2 | `VIEW_INDEX` | `src/header.c` -- found `parse_header` and `read_u32` |
| 3 | `VIEW_FUNCTION` | `src/header.c :: parse_header` -- saw that `pkt->length` comes from untrusted input |
| 4 | `VERDICT` | `vulnerable / very_high` |

---

## Stage 3: Read the trace

Every run writes a JSONL file to `results/traces/{run_id}/{function}.jsonl`.
One JSON object per line; the last line is the summary.

**Example trace** (`copy_payload.jsonl`):

```jsonl
{"round": 1, "action": "VIEW_FUNCTION", "args": {"file": "src/util.c", "symbol": "copy_payload"}, "observation_summary": "int copy_payload(...) {\n    memcpy(dst, src, src_len); ...", "tokens_in": 612, "tokens_out": 38, "latency_ms": 843.2, "raw_response_id": "chatcmpl-abc123"}
{"round": 2, "action": "VIEW_INDEX",    "args": {"file": "src/header.c"}, "observation_summary": "Functions in src/header.c:\n  read_u32  [lines 6-11]\n  parse_header  [lines 13-25]", "tokens_in": 780, "tokens_out": 29, "latency_ms": 612.1, "raw_response_id": "chatcmpl-abc124"}
{"round": 3, "action": "VIEW_FUNCTION", "args": {"file": "src/header.c", "symbol": "parse_header"}, "observation_summary": "int parse_header(...) { pkt->length = read_u32(buf); ... copy_payload(..., pkt->length); }", "tokens_in": 1102, "tokens_out": 41, "latency_ms": 731.4, "raw_response_id": "chatcmpl-abc125"}
{"round": 4, "action": "VERDICT",       "args": {"label": "vulnerable", "confidence": "very_high"}, "observation_summary": "copy_payload calls memcpy without bound check ...", "tokens_in": 1327, "tokens_out": 89, "latency_ms": 1204.7, "raw_response_id": "chatcmpl-abc126"}
{"round": "final", "verdict": "vulnerable", "confidence": "very_high", "rationale": "copy_payload calls memcpy(dst, src, src_len) without checking that src_len is within dst_size ...", "total_rounds": 4, "total_tokens": 3821, "total_latency_ms": 3391.4, "terminated_by": "voluntary"}
```

Trace fields:

| Field | Description |
|---|---|
| `round` | Round number (or `"final"` for the summary line) |
| `action` | One of `VIEW_INDEX`, `VIEW_FUNCTION`, `EXPAND_SUBGRAPH`, `VERDICT`, `PARSE_ERROR` |
| `args` | Action arguments |
| `observation_summary` | First 500 chars of what the agent observed |
| `tokens_in` / `tokens_out` | Token counts for this round |
| `latency_ms` | Wall-clock time for the LLM call |
| `raw_response_id` | Provider response ID for debugging |

---

## Configuration

Copy `configs/default.yaml` and adjust as needed:

```yaml
k0: 1          # initial BFS hop radius around the target file
kmax: 10       # maximum hop radius (EXPAND_SUBGRAPH stops here)
T: 20          # maximum rounds before a forced verdict is issued
temperature: 0.0
max_tokens: 4096

view_function_token_limit: 4000   # truncate large function bodies
view_index_entry_limit: 200       # cap VIEW_INDEX results

max_parse_retries: 3   # retry malformed JSON up to 3 times before forced verdict

cache_dir: data/repos_cache    # cloned remote repos land here
results_dir: results/traces    # trace JSONL files land here
backend: deepseek-v3
```

Pass a custom config with `--config`:

```bash
uv run scout run --repo ... --file ... --function ... --config configs/default.yaml
```

---

## Project layout

```
src/scout/
  cli.py                    # Typer entry points
  config.py                 # pydantic Settings + YAML loader
  indexer/
    repo_loader.py          # git clone / local path -> RepoHandle
    file_graph.py           # #include resolution -> directed FileGraph
    function_index.py       # tree-sitter -> FileIndex + intra-file call map
  agent/
    actions.py              # four action dataclasses + JSON schema
    parser.py               # robust JSON parser with retry logic
    context.py              # per-round prompt assembly + truncation
    tracer.py               # JSONL trace writer
    loop.py                 # Algorithm 1: the exploration loop
    prompts/                # system_v1.md, action_select_v1.md, ...
  backends/
    base.py                 # LLMBackend protocol + CompletionResult
    deepseek.py             # DeepSeek-V3 via OpenAI-compatible API
    anthropic.py            # Claude 3.5 Sonnet via Anthropic SDK
    openai_compat.py        # GPT-4o via OpenAI SDK
    qwen.py                 # stub (cross-backbone phase)
  eval/                     # populated in dataset phase (D1+)
tests/
  fixtures/mini_repo/       # tiny C project with a real buffer overflow
  test_file_graph.py
  test_function_index.py
  test_action_parser.py
  test_context_builder.py
  test_loop_termination.py  # FakeBackend-based loop tests (no LLM)
  test_smoke.py             # live end-to-end test (SCOUT_LIVE=1)
configs/
  default.yaml
```

---

## Development

```bash
uv run pytest -m "not live"          # all offline tests (60 tests, no API key needed)
SCOUT_LIVE=1 uv run pytest -m live  # live end-to-end smoke test (requires API key)
uv run ruff check src tests          # lint
uv run ruff format src tests         # format
uv run pyright src/scout             # type check
```

Running a backend health check:

```bash
uv run python -m scout.backends.deepseek
# Response: 'OK'
# Tokens in/out: 9/2
# Latency: 487ms
```

---

## Confidence scoring

`VERDICT` requires one of five confidence levels, mapped to a numeric score used for AUC:

| Level | Score |
|---|---|
| `very_low` | 0.1 |
| `low` | 0.3 |
| `medium` | 0.5 |
| `high` | 0.7 |
| `very_high` | 0.9 |

---

## Conventions

- No em-dashes in code comments or documentation. Use commas or parentheses instead.
- All LLM calls use temperature 0 for determinism.
- Prompt templates live under `src/scout/agent/prompts/` with a version suffix (`_v1.md`).
- Never call an LLM from a unit test. Use the `FakeBackend` in `test_loop_termination.py`.
- `uv` only -- never `pip` or bare `python`.
