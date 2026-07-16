# 04 — Trust, quality gates, budget, escalation

## Quality by construction

The trust model assumes agents hallucinate and drift. Therefore:

1. **Gates are code, not opinion.** `run_quality_gates` executes real tools in the
   project workspace:
   - `pytest` — tests must exist (zero collected tests fails the gate) and pass;
   - `ruff check` — lint clean;
   - smoke run — the declared entry point must start and answer a scripted probe.
   A gate returns `GateResult{passed, output}`; workflow logic branches on `passed` only.
2. **No self-certification.** The developer's "done" is meaningless; only the gate result
   advances a ticket. The reviewer sees the *diff and the gate report*, not the
   developer's claims.
3. **Separation of duties by construction.** The reviewer activity has read-only access;
   QA compares behavior against acceptance criteria it did not write the code for;
   deployment only takes a QA-accepted workspace.
4. **Human sign-off where stakes are high.** Architecture approval is a blocking gate by
   default (policy-configurable). Escalations (security findings, budget overruns,
   exhausted retries) open the same kind of gate.
5. **Opt-in per-ticket sign-off.** With `require_ticket_approval` (set at submission via
   `--require-ticket-approval`, or toggled live via `factory ticket-approval <id> on|off`
   or the board), every completed ticket opens a `ticket_approval` gate: approve accepts
   the work; reject sends it back to the developer with your note as guidance, bounded by
   `max_review_rounds` before the ticket is dropped.

## Budget & economic accountability

Every project gets a `Budget{max_usd, warn_ratio}`. Every LLM call reports
`Usage{input_tokens, output_tokens, usd}` which the activity appends to `ledger.jsonl`
and returns to the workflow, which accumulates `spent_usd`.

- The workflow calls `budget.status()` before each agent step:
  - `OK` → proceed;
  - `WARN` (≥ warn_ratio, default 80%) → `budget_warning` event, proceed;
  - `EXCEEDED` → open a budget escalation gate: human chooses raise / descope / abort.
- Cost-aware tradeoffs: role definitions carry a model tier (cheap model for mechanical
  steps, strong model for architecture/review) — with the scripted provider this is
  simulated but the ledger mechanics are identical.
- `factory status` shows spent vs. budget; the ledger gives per-role, per-phase breakdown —
  effort vs. value is inspectable like an agency invoice.

## Escalation ladder

Agents are instructed — and structurally forced — to escalate instead of guessing:

| Trigger | Detected by | Route |
|---|---|---|
| Malformed role output | pydantic parse (activity) | retry with validation error, then activity failure |
| Gate failures persist (3 attempts) | TicketWorkflow counter | ticket escalation gate (human: retry with guidance / reassign / drop) |
| Review rounds exhausted | TicketWorkflow counter | same |
| Agent signals `escalation` in output | role output model | routed per type: question→PO/customer, risk→human gate |
| Budget exceeded | ProjectWorkflow check | budget gate |
| Smoke test fails at deploy | deploy activity | deploy escalation gate |
| Approval gate timeout | workflow timer | reminder event; gate stays open (project parks) |

Every escalation is an event + an open gate visible in `factory gates` and the Temporal
UI. There is no code path where an exhausted loop silently proceeds.

## Failure & recovery semantics

- **Worker crash / restart**: Temporal replays; in-flight activity retries; no state loss.
- **LLM flakiness**: activity retry policy (exponential backoff); structured-output
  parse failures retry with the error in context.
- **Human absent**: gates park the project indefinitely (durable); reminder events fire
  on a timer.
- **Generated code hangs**: gates run with hard subprocess timeouts; a timeout is a
  normal gate failure fed back to the developer.
