# 03 — Lifecycle and nested feedback loops

## Project lifecycle (ProjectWorkflow phases)

```
INTAKE ──► DISCOVERY ──► ARCH_GATE ──► DELIVERY ──► DEPLOY ──► RETRO ──► DONE
   │            │            │      (increment loop)  │
   └─ customer  └─ BA/Arch   └─ human approval        └─ smoke-test gate
      Q&A          artifacts     (reject → back to        (fail → escalate)
                                  DISCOVERY with reason)
```

Any phase can also end in `ESCALATED` (parked, waiting for a human) or `CANCELLED`.
`pause`/`resume`/`redirect` signals work in every phase: pause parks the workflow at the
next step boundary; redirect injects operator guidance that is appended to the next
agent's context.

## The three loop tiers

### Fast loop — seconds/minutes, per ticket (`TicketWorkflow`)
```
Developer writes code+tests → gates run (pytest, ruff) → fail? feed errors back → retry
                                                       → pass? reviewer → changes? back
```
- Objective signal: gate output. The agent never self-certifies.
- Bounded: max 3 developer attempts, max 2 review rounds → then `Escalation`.
- Everything (attempt diffs, gate logs, review notes) lands in `artifacts/reports/`.

### Medium loop — per increment (sprint) inside DELIVERY
```
pick next story batch → tickets (fast loops) → QA acceptance vs. story AC
→ increment demo artifact → customer feedback signal → re-prioritize backlog
```
- Objective signals: QA per-story accept/reject; customer feedback text.
- QA rejection reopens tickets with the QA report attached (bounded, then escalate).
- The demo is a real runnable state of the workspace, not a status message —
  discovery is continuous, the customer reacts to working software each increment.

### Slow loop — per project and across projects
```
budget & satisfaction signals during the project → deployment outcome
→ retrospective distills Lessons → factory memory → next project's prompts
```
- Objective signals: total cost vs. budget, gate pass rates, attempts per ticket,
  number of escalations, customer feedback sentiment.
- The retrospective improves the *factory* (prompt guidance, e.g. "developer tickets
  for CLI apps: always pin stdout encoding"), not the delivered product.

## Waiting is a feature

Most of a project's wall-clock life is waiting — for gate approvals, customer feedback,
budget decisions. Temporal makes waiting durable and free: the workflow parks on
`wait_condition`, survives worker restarts, and resumes on the signal. This is what lets
a human "take over a step" without breaking the process: pause, edit artifacts on disk
(they're just files/git), resume — the next activity reads the edited state.

## Intervention model (signals × any time)

| Signal | Effect |
|---|---|
| `pause` / `resume` | Workflow stops before the next step; state stays queryable |
| `redirect <text>` | Text is queued as operator guidance into the next agent call(s) |
| `approve/reject <gate>` | Resolves an open `ApprovalGate` (arch sign-off, budget raise, escalation) |
| `customer_feedback <text>` | Feeds the medium loop; PO folds it into the backlog |
| `cancel` | Graceful stop; retrospective still runs on whatever happened |

Queries (`status`, `budget`, `open_gates`) are read-only and always available; the same
information is mirrored to `project.json`/`events.jsonl` so transparency does not even
require a running Temporal connection.
