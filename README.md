# SCOUT Reproduction

Reproduction of the SCOUT vulnerability-detection framework (Gao et al., IEEE Access).

SCOUT is a single-LLM agent that explores a C/C++ repository by calling four tools
in a loop: VIEW_INDEX, VIEW_FUNCTION, EXPAND_SUBGRAPH, and VERDICT.

## Quickstart

```bash
uv sync
uv run scout --help
```

## Usage

**Index a repository:**
```bash
uv run scout index --repo /path/to/repo --commit <sha>
```

**Run analysis on a function:**
```bash
uv run scout run \
  --repo /path/to/repo \
  --file src/util.c \
  --function copy_payload \
  --backend deepseek-v3
```

## Backends

Set the corresponding environment variable before running:

- `deepseek-v3`: set `DEEPSEEK_API_KEY`
- `claude-3-5-sonnet`: set `ANTHROPIC_API_KEY`
- `gpt-4o`: set `OPENAI_API_KEY`

## Development

```bash
uv add --dev <package>    # add a dev dependency
uv run pytest -x          # run tests
uv run ruff check src tests
uv run ruff format src tests
uv run pyright
```

## Conventions

- No em-dashes in code comments or documentation. Use commas or parentheses instead.
- All LLM calls use temperature 0 for determinism.
- Prompt templates live under `src/scout/agent/prompts/` with a version suffix (`_v1.md`).
- Traces are written to `results/traces/{run_id}/{function_name}.jsonl`.