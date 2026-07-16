# ADR-0001: Temporal for orchestration

**Status**: accepted · **Date**: 2026-07-15

## Context
The factory's control plane must (a) run projects lasting hours-to-weeks that are mostly
*waiting* on humans and gates, (b) survive crashes without losing state, (c) let humans
pause/steer/approve mid-flight, (d) be observable step-by-step, and (e) keep process
logic deterministic while agent activities are flaky and non-deterministic.

## Options considered
1. **Plain asyncio + a state file** — simplest, but recovery, signals, retries, timers,
   and observability all become bespoke code; exactly the parts that must be trustworthy.
2. **Queue + state machine (Celery/RQ + DB)** — durable-ish, but long waits and
   human-in-the-loop signals are awkward (polling), and workflow logic fragments across
   task boundaries.
3. **Temporal (temporalio SDK)** — durable execution: workflow code *is* the state
   machine; signals/updates/queries built in; per-activity retry policies; timers for
   gate reminders are one line; Web UI shows history for free; child workflows mirror
   the org structure.

## Decision
Temporal. The domain is the textbook case for durable execution, and the requirement
"humans can intervene without breaking the process" maps 1:1 onto signals + replay.

## Consequences
- Workflow code must be deterministic → all LLM/file/subprocess work lives in
  activities; payloads must be serializable (pydantic converter).
- Dev dependency on a running Temporal server; mitigated by the zero-config
  `temporal server start-dev` binary and by keeping all state mirrored to disk so
  read-only transparency works even without Temporal.
- Versioning of in-flight workflows on code change is a real (later) concern; the
  prototype accepts restarts of in-flight projects on redeploy.
