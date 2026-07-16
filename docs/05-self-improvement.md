# 05 — Self-improvement: factory memory and retrospectives

The factory should compound: project N+1 should be cheaper and better than project N
because the factory learned, independent of any model upgrade.

## Mechanism (prototype)

1. **Evidence collection is free** — it's the event log and ledger that already exist:
   attempts per ticket, which gates failed and why, escalations raised, budget spent per
   role, QA reject reasons, customer feedback text.
2. **Retrospective step** (last phase of every project): the retrospective agent reads a
   digest of the event log and produces `Lesson[]`:
   ```json
   {"role": "developer", "context": "python-cli", "lesson": "ruff failed twice on unused imports; instruct developer to run imports mentally before emitting", "evidence": "project p-42: gate failures #2,#3", "score_hint": 0.7}
   ```
3. **Storage**: appended to `.factory/memory/lessons.jsonl` — plain, inspectable,
   human-editable (an operator can delete a bad lesson with a text editor).
4. **Injection**: `run_agent` selects lessons matching the role (and context tag) and
   appends them to the system prompt under "Lessons from previous projects".
5. **Hygiene**: capped number of lessons injected (most recent first); duplicate-ish
   lessons are collapsed by the retrospective agent itself, which sees existing lessons
   for its roles before writing new ones.

## What improves, concretely

| Signal observed | Lesson type | Effect on next project |
|---|---|---|
| Repeated gate failure patterns | role guidance (developer) | fewer fast-loop iterations → cheaper tickets |
| QA rejections citing ambiguous AC | role guidance (BA) | more testable stories up front |
| Architecture rework after human reject | role guidance (architect) | better first proposals, fewer human round-trips |
| Budget overrun in a phase | process guidance (PO) | smaller increments, earlier demos |

## Honest limits of the prototype

- Lessons are prompt-injected guidance, not statistical policy optimization; there is no
  A/B evaluation of whether a lesson helps (roadmap: score lessons by before/after gate
  pass rates).
- Retrospective quality depends on the LLM; with the scripted provider the mechanism is
  exercised end-to-end but lessons are canned.
- Factory-level metrics (cost per accepted story, attempts per ticket) are computed and
  logged, but no dashboard aggregates them across projects yet.
