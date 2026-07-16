# 06 — Roadmap: prototype scope vs. next steps

## In the prototype (v0)

- Full pipeline: intake → discovery → human arch gate → ticket delivery with structural
  gates → QA acceptance → increment feedback → deploy (package + smoke) → retrospective.
- Temporal orchestration: durable ProjectWorkflow + TicketWorkflow children, signals
  (pause/resume/redirect/approve/feedback/cancel), queries, pydantic payloads.
- Agent runtime with provider abstraction: deterministic ScriptedProvider (offline
  default) and AnthropicProvider (Claude, structured output).
- On-disk project store: workspace git repo, artifacts, events.jsonl, ledger.jsonl.
- Budget ledger + enforcement + escalation gates; attempt caps everywhere.
- Factory memory: retrospective → lessons.jsonl → prompt injection.
- CLI: submit / status / gates / approve / reject / feedback / redirect / pause / resume /
  events / worker / demo.
- Tests: unit (domain, gates, budget, scripted roles) + end-to-end chatbot scenario
  against a real Temporal dev server.

## Next steps (ordered by leverage)

1. **Real LLM hardening** — run the full scenario matrix on Claude; add output-repair
   loops and per-role model tiers (cheap/strong) with measured cost deltas.
2. **Parallel tickets** — TicketWorkflows are already children; add workspace isolation
   (branch per ticket + merge activity) to run them concurrently.
3. **Standard tooling instead of files** — swap the artifact store's ticket backend for
   GitHub Issues/PRs (the store is an interface; tickets already have stable IDs).
   PRs become the review surface; CI becomes an external gate.
4. **Clickable prototypes in discovery** — a "prototype" ticket type whose deliverable is
   a static mock the customer clicks before real tickets are cut.
5. **Sandboxing** — run gates and smoke tests in containers; resource/network limits.
6. **Real deployment targets** — docker image + local compose up as "staging", then a
   cloud adapter; DevOps role gets rollback duties.
7. **Lesson evaluation** — track gate-pass-rate deltas per injected lesson; drop lessons
   that don't measurably help (close the self-improvement loop with evidence).
8. **Factory dashboard** — cross-project metrics (cost per story, escalation rate,
   time-to-first-demo) rendered from ledgers/event logs.
9. **Multi-project scheduling** — worker pools per role, fairness/budget arbitration
   between concurrent projects (Temporal task queues make this mostly configuration).
