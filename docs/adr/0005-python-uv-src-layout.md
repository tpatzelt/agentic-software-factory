# ADR-0005: Python 3.12+, uv, src layout, pydantic v2

**Status**: accepted · **Date**: 2026-07-15

## Context
Prototype constraints: Python required; fast setup in a devcontainer; strong typing at
role boundaries; temporalio SDK compatibility (>=3.10, abi3 wheels).

## Decision
- **uv** for env + lockfile (no pip/poetry present in the container; uv also provisions
  interpreters if needed).
- **src layout** (`src/factory/`) to keep imports honest in tests.
- **pydantic v2** models for all contracts and Temporal payloads via
  `temporalio.contrib.pydantic` data converter.
- **typer + rich** for the CLI; **pytest (+asyncio)**, **ruff** for the factory's own
  quality bar (the factory should pass the gates it imposes on its products).

## Consequences
- Single `uv sync` bootstrap; `uv run factory …` entry point.
- The generated products' gates also use the same toolchain (pytest/ruff), available in
  the factory's venv — products don't need their own environments in the prototype.
