# Agentic Software Factory

A prototype of a software delivery organization staffed by AI agents. The factory takes
vague customer intent ("I want a chatbot") and turns it into a deployed, verified software
artifact — through elicitation, iterative delivery, structural quality gates, and human
oversight, not through one big blind generation step.

## What makes it a *factory*, not a script

| Principle | How it shows up here |
|---|---|
| Outcome-oriented delivery | Intent → brief → requirements → increments → deployed artifact; ambiguity resolved *inside* the factory |
| Organizational mimicry | Product Owner, Business Analyst, Architect, Developer, QA, Reviewer, DevOps — each with a bounded contract ([docs/02-roles.md](docs/02-roles.md)) |
| Radical transparency | Every event in an append-only `events.jsonl`; every artifact a file on disk; live state queryable via Temporal (UI + CLI) |
| Human steerability | Pause / redirect / approve / feedback are Temporal signals; approval gates block the workflow until a human (or policy) decides |
| Nested feedback loops | Fast: dev↔test gate loop. Medium: sprint review + QA acceptance. Slow: customer feedback + retrospective ([docs/03-loops-and-lifecycle.md](docs/03-loops-and-lifecycle.md)) |
| Quality by construction | Gates (pytest, ruff, smoke run) are *workflow code*, not agent discretion — nothing ships without passing them |
| Economic accountability | Token/cost ledger per project; budget checks in the workflow; over-budget → escalation, never silent overrun |
| Graceful escalation | Typed escalations open gates the workflow waits on; agents are told to escalate, and the orchestrator enforces attempt limits |
| Self-improvement | Retrospective agent distills lessons into factory memory, injected into future projects' prompts |

## Quickstart

```bash
uv sync                                   # install dependencies
uv run pytest                             # unit tests (offline, deterministic)

# Terminal 1: Temporal dev server (installed CLI) — UI at http://localhost:8233
temporal server start-dev

# Terminal 2: the factory's worker (its "workforce")
uv run factory worker

# Terminal 3: act as the customer
uv run factory submit "I want a chatbot"      # returns a project id
uv run factory submit "..." --require-ticket-approval  # every ticket waits for your sign-off
uv run factory status <project-id>            # live state, budget, phase
uv run factory gates <project-id>             # open approval gates / escalations
uv run factory approve <project-id> <gate-id> # human sign-off
uv run factory ticket-approval <project-id> on|off     # toggle per-ticket sign-off live
uv run factory feedback <project-id> "make it friendlier"
uv run factory events <project-id>            # full audit trail

# Terminal 4 (optional): the kanban board — http://127.0.0.1:8642
uv run factory board
```

The **board** is a jira-like kanban view over every project: tickets move across
To&nbsp;do / In&nbsp;progress / Done / Escalated / Dropped columns as agents work, each
agent's task count and spend is visible, open gates can be approved or rejected with a
note, per-ticket approval can be toggled per project, and customer feedback can be sent —
all backed by the same Temporal signals the CLI uses.

## LLM providers

By default agents run on a deterministic **scripted provider** (no API key needed) so the
full pipeline is demonstrable and testable offline. Select a real provider with
`FACTORY_LLM` (ADR-0002 — same role contracts on every provider):

| `FACTORY_LLM` | Backend | Requires | Model override |
|---|---|---|---|
| `scripted` (default) | deterministic offline scenario | — | — |
| `anthropic` | Claude via the Anthropic SDK (structured outputs) | `ANTHROPIC_API_KEY` | `FACTORY_ANTHROPIC_MODEL` |
| `claude_agent` | Claude Agent SDK: roles run on the local Claude Code harness | `claude` CLI + credentials | `FACTORY_CLAUDE_AGENT_MODEL` |
| `deepseek` | DeepSeek chat-completions API (JSON mode) | `DEEPSEEK_API_KEY` | `FACTORY_DEEPSEEK_MODEL` (`deepseek-chat` / `deepseek-reasoner`), `DEEPSEEK_BASE_URL` |

Delivered software lands in `.factory/projects/<id>/workspace/` — a real git repo with
source, tests, and a run script. `uv run factory demo` runs the whole chatbot scenario
end-to-end without needing separate terminals.

## Documentation map

- [docs/00-vision.md](docs/00-vision.md) — goals, non-goals, design tenets
- [docs/01-architecture.md](docs/01-architecture.md) — layers, components, data flow
- [docs/02-roles.md](docs/02-roles.md) — role contracts and handovers
- [docs/03-loops-and-lifecycle.md](docs/03-loops-and-lifecycle.md) — workflow design, nested loops
- [docs/04-trust-quality-budget.md](docs/04-trust-quality-budget.md) — gates, budget, escalation
- [docs/05-self-improvement.md](docs/05-self-improvement.md) — factory memory & retrospectives
- [docs/06-roadmap.md](docs/06-roadmap.md) — prototype scope vs. next steps
- [docs/adr/](docs/adr/) — architecture decision records

## Repository layout

```
src/factory/
├── domain/          # pydantic models: project, tickets, budget, events, gates
├── agents/          # agent runtime: LLM abstraction, role definitions, prompts
│   ├── providers/   # anthropic, claude_agent (Claude Agent SDK), deepseek, scripted
│   └── roles/       # role contracts: PO, BA, architect, developer, QA, devops...
├── orchestration/   # Temporal workflows, activities, worker
├── artifacts/       # project workspace + artifact store (files as source of truth)
├── board/           # kanban board web UI (factory board)
├── gates/           # structural quality gates (pytest, ruff, smoke run)
├── memory/          # cross-project factory memory (lessons)
└── cli.py           # customer/operator CLI (typer)
```
