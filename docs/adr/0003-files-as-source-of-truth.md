# ADR-0003: Filesystem artifacts (git workspace) as source of truth

**Status**: accepted · **Date**: 2026-07-15

## Context
Radical transparency and human takeover require that every piece of work be inspectable
and *editable* with standard tools, independent of the orchestrator being up.

## Decision
All durable state lives on disk under `.factory/`: project brief/stories/architecture as
markdown+json artifacts, tickets as json, gate/review/QA reports as json, an append-only
`events.jsonl`, a cost `ledger.jsonl`, and the product itself in `workspace/` as a real
git repository (committed per accepted ticket). Temporal holds the *control* state
(where we are, what's blocked); files hold the *content*. Workflow queries and
`project.json` snapshots mirror control state to disk for offline reading.

## Alternatives
A database (cleaner queries, transactions) or a SaaS tracker (Jira/GitHub) as primary
store. Rejected for the prototype: both reduce hackability and human takeover ("edit the
story file, resume") — and the store is behind an interface, so GitHub Issues/PRs can
replace the ticket backend later (roadmap #3).

## Consequences
- Human takeover = pause → edit files / git commit → resume; no special tooling.
- Diffable history of the product via git; auditable history of the process via events.jsonl.
- Concurrency is limited (single writer per project assumed) — acceptable: the workflow
  serializes writes through activities.
