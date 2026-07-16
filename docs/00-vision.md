# 00 — Vision

## The problem

Single-shot code generation fails on real software work for a structural reason: the
customer's intent is vague, the acceptance criteria are unknown even to the customer, and
an LLM that guesses silently produces the wrong thing with high confidence. Real software
organizations solve this with *process*: role specialization, iterative delivery, review
gates, and continuous customer contact. The factory reproduces that process with agents.

## What the factory is

A durable, observable pipeline that turns **vague intent into deployed software**:

```
"I want a chatbot"
   → intake (Product Owner clarifies, drafts brief, asks the customer only what matters)
   → discovery (Business Analyst writes user stories; Architect picks the design)
   → [human gate: architecture sign-off]
   → iterative delivery (Developer ↔ quality gates per ticket; QA accepts per increment;
      customer sees a demo and gives feedback each increment)
   → deployment (DevOps packages, smoke-tests, produces a runnable artifact)
   → retrospective (lessons feed the *next* project)
```

## Design tenets

1. **The orchestrator is deterministic; the agents are not.** Process control — what
   happens next, what blocks what, when to stop retrying, when a human must decide — lives
   in workflow code (Temporal), never in an LLM's judgment. Agents fill in content;
   workflows enforce structure. This is the core trust mechanism.

2. **Files are the source of truth.** Briefs, stories, tickets, code, test reports, and
   the event log are plain files in a per-project workspace (a git repo). Anything an
   agent "knows" that isn't in an artifact doesn't exist. Humans can read, diff, and edit
   everything with standard tools.

3. **Every hand-off is a typed contract.** A role receives a typed input and must produce
   a typed output (pydantic models). Malformed output is a retryable failure, not a
   ripple of garbage downstream.

4. **Verification is structural.** Quality gates (tests, lint, smoke run) are activities
   invoked by the workflow. An agent cannot mark its own work done; the gate does.

5. **Humans steer through the same channels as everything else.** Pause, redirect,
   approval, and feedback are Temporal signals; escalations open gates the workflow
   waits on. Intervention never requires killing or restarting the process.

6. **Cost is a first-class signal.** Every LLM call reports token usage to a per-project
   ledger; the workflow checks the budget between steps and escalates before overrunning.

## Non-goals of this prototype

- Production-grade sandboxing of generated code (gates run in a subprocess, not a jail).
- Real cloud deployment ("deploy" = package + smoke-test + run script in the workspace).
- Sophisticated backlog economics (prioritization is simple; the *interfaces* are the point).
- Fine-grained parallel multi-agent negotiation (roles run as sequenced activities; the
  contracts make parallelization a later, mechanical change).

## Success criteria for the prototype

1. `factory submit "I want a chatbot"` produces, unattended except for one architecture
   approval, a working chatbot with passing tests and a run script in the workspace.
2. At any moment, `factory status` / `factory events` / the Temporal UI show exactly
   where the project is, what it has cost, and why.
3. Killing the worker mid-project and restarting it resumes the project without loss.
4. A rejected gate, an over-budget project, and a stuck developer all end in a visible
   escalation, never a silent guess.
5. The retrospective writes lessons that the next project's agents receive in their prompts.
