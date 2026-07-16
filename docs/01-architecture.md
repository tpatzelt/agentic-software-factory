# 01 — Architecture

## Layer diagram

```mermaid
flowchart TB
    subgraph Human["Humans (customer / operator)"]
        CLI["factory CLI"]
        TUI["Temporal Web UI"]
    end

    subgraph Orchestration["Orchestration (Temporal) — deterministic"]
        PW["ProjectWorkflow<br/>(slow loop: phases, gates, budget)"]
        TW["TicketWorkflow ×N<br/>(fast loop: dev ↔ verify)"]
        PW -->|child workflows| TW
    end

    subgraph Activities["Activities — side effects, retryable"]
        RA["run_agent(role, task)"]
        QG["run_quality_gates"]
        DEP["deploy_project"]
        EV["append_event / ledger"]
    end

    subgraph Runtime["Agent runtime — non-deterministic"]
        AG["Agent loop"]
        LLM["LLM provider<br/>(anthropic | scripted)"]
        AG --> LLM
    end

    subgraph State["State on disk (source of truth)"]
        WS[".factory/projects/&lt;id&gt;/<br/>workspace/ (git repo)"]
        ART["artifacts/ (brief, stories, arch, reports)"]
        LOG["events.jsonl · ledger.jsonl"]
        MEM[".factory/memory/lessons.jsonl"]
    end

    CLI -->|signals: approve, feedback,<br/>pause, redirect| PW
    CLI -->|queries: status, budget, gates| PW
    TUI --- PW
    PW --> Activities
    TW --> Activities
    RA --> AG
    Activities --> State
    MEM -.->|injected into prompts| RA
```

## Components

### Domain (`factory/domain/`)
Pydantic models shared by every layer: `ProjectState`, `ProjectBrief`, `UserStory`,
`ArchitectureSpec`, `Ticket`, `GateResult`, `ApprovalGate`, `Escalation`, `Budget`,
`CostLedgerEntry`, `FactoryEvent`. These models *are* the hand-over contracts: a role's
output type is the next role's input type. All Temporal payloads are these models
(serialized via pydantic data converter), so the Temporal UI shows readable state.

### Agent runtime (`factory/agents/`)
- `LLMProvider` protocol: `complete(system, messages, response_model) -> (parsed, usage)`.
  Two implementations:
  - `ScriptedProvider` — deterministic, offline; returns realistic role outputs for known
    scenarios (used for tests and the default demo). Keeps the *process* honest: scripted
    developer output still has to pass real pytest/ruff gates.
  - `AnthropicProvider` — Claude with structured (JSON-schema-constrained) output.
- `Role` definitions bind: name, system prompt, input/output models, escalation policy.
  Prompts state the role's boundary explicitly ("you do not write code", "escalate if…").

### Orchestration (`factory/orchestration/`)
- `ProjectWorkflow` — one per project; phases: intake → discovery → arch gate →
  delivery loop (sprints of tickets) → deployment → retrospective. Holds signal handlers
  (`approve`, `customer_feedback`, `pause`, `resume`, `redirect`, `cancel`) and queries
  (`status`, `budget`, `open_gates`, `events_tail`).
- `TicketWorkflow` — child workflow per ticket: developer attempt → quality gates →
  feed failures back → reviewer check; bounded attempts, then escalate.
- Activities wrap every side effect: agent calls, gate runs, file writes, event append,
  ledger updates, deployment. Retries/timeouts are configured per activity.

### Artifacts (`factory/artifacts/`)
`ProjectStore` owns the on-disk layout below. Files are written by activities only.

```
.factory/
├── memory/lessons.jsonl            # cross-project factory memory
└── projects/<project-id>/
    ├── project.json                # ProjectState snapshot (for CLI without Temporal)
    ├── events.jsonl                # append-only audit log
    ├── ledger.jsonl                # cost ledger (per LLM call)
    ├── artifacts/
    │   ├── brief.md / brief.json
    │   ├── stories.json
    │   ├── architecture.md / architecture.json
    │   ├── tickets/<ticket-id>.json
    │   └── reports/<gate|review|qa|deploy>-*.json
    └── workspace/                  # git repo of the product being built
        ├── src/ · tests/ · README.md · run.sh
        └── .git/
```

### Gates (`factory/gates/`)
Structural verification, run as subprocesses inside the project workspace:
`pytest` (tests must exist *and* pass), `ruff check`, and a smoke run of the delivered
entry point. Gates return `GateResult` with full output — failures are fed back verbatim
to the developer agent on the next attempt.

### Memory (`factory/memory/`)
Retrospective agent distills the project's event log into `Lesson` records
(tagged by role/phase). `run_agent` injects relevant lessons into role prompts on
subsequent projects.

## Key data flows

**Human approval.** Workflow creates `ApprovalGate`, persists it (event + file), then
`await workflow.wait_condition(gate resolved or timeout)`. CLI `factory approve|reject`
sends the `approve` signal. Timeout → escalation event, gate stays open (the project
parks; durable execution makes waiting days free). `auto_approve` policy exists for demos.

**Budget enforcement.** Every `run_agent` activity returns token usage; the workflow
accumulates it into `Budget`. Before each costly step it calls `budget.check()`:
`warn` threshold → event; `exceeded` → an escalation gate (continue with raised budget /
descope / abort — a human decision, via the same approval mechanism).

**Failure feedback (fast loop).** `TicketWorkflow` gives the developer agent the gate
output of the previous attempt. Attempts are capped (default 3); the cap is workflow
code, so a looping agent physically cannot burn the budget.

## Why Temporal (summary — full reasoning in ADR-0001)

Durable execution matches the domain: projects are long-lived, mostly *waiting* (for
humans, for gates), and must survive process restarts. Signals/queries give human
steerability and transparency for free; child workflows mirror the org hierarchy;
per-activity retries handle flaky LLM calls; the Web UI is a built-in observability
surface. The prototype uses the local dev server (`temporal server start-dev`).
