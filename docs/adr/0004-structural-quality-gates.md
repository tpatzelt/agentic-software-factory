# ADR-0004: Quality gates as workflow-enforced code, not agent judgment

**Status**: accepted · **Date**: 2026-07-15

## Context
Agents can hallucinate success. If "is this good?" is answered by the same class of
component that produced the work, drift compounds silently.

## Decision
Every transition that matters is guarded by a gate the orchestrator runs:
- ticket done ⇔ pytest passes (≥1 test collected), ruff clean;
- increment done ⇔ QA role accepts against acceptance criteria it didn't implement;
- deploy done ⇔ smoke run of the packaged artifact answers a probe;
- architecture / budget-raise / persistent-failure ⇔ human approval gate.
Gate results are data (`GateResult`), branching on them happens in deterministic
workflow code, and attempt caps are enforced there too. Agents receive gate output as
feedback but cannot override it.

## Consequences
- A "lazy" or hallucinating agent converts into visible gate failures and eventually an
  escalation — never into a shipped artifact.
- Gates cost time (subprocess runs per attempt); acceptable, and they're the same gates
  a human team would run in CI.
- Gate coverage defines real quality ceiling: what gates don't check, agents can still
  get wrong — hence QA-vs-acceptance-criteria as a semantic gate on top of mechanical ones.
