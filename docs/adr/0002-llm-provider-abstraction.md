# ADR-0002: LLM provider abstraction with a deterministic scripted provider

**Status**: accepted · **Date**: 2026-07-15

## Context
Agent output quality is orthogonal to the factory's *process* correctness, but LLM calls
are slow, cost money, need keys, and are non-deterministic — poison for CI and for
demonstrating orchestration behavior (gates, escalation, budget) reliably.

## Decision
A minimal `LLMProvider` protocol (`complete(system, messages, response_model) →
(parsed_model, usage)`) with two implementations:
- **ScriptedProvider** (default): deterministic outputs per (role, task kind), realistic
  enough that the *real* gates still do real work — the scripted developer emits actual
  Python that must pass actual pytest/ruff; a scripted "buggy first attempt" mode
  exercises the failure-feedback loop.
- **AnthropicProvider**: Claude with JSON-schema-constrained output parsed into the same
  models. Selected via `FACTORY_LLM=anthropic`.

Structured output is mandatory in the protocol: every role call names its output model,
and parsing happens at the boundary.

## Consequences
- The whole pipeline (including end-to-end tests) runs offline and deterministically.
- Provider swap is one env var; role prompts/contracts are provider-independent.
- Risk: scripted outputs can drift from what real models produce; mitigated by keeping
  scripted content minimal and by the contract-first design (both providers must satisfy
  the same pydantic models).
