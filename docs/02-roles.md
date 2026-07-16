# 02 — Roles and hand-over contracts

Each role is an agent with a bounded responsibility, a typed input, a typed output, and
an explicit escalation policy. The output of one role is the input of the next — the
pydantic model *is* the hand-over contract. Roles never call each other directly; the
workflow sequences them, so every hand-off is observable and interruptible.

## Role table

| Role | Consumes | Produces | Boundary (what it must NOT do) | Escalates when |
|---|---|---|---|---|
| **Product Owner** | raw customer intent, customer feedback | `ProjectBrief` (goal, target users, in/out of scope, assumptions, open questions), backlog priorities | write requirements detail, design, or code | intent is contradictory or too vague to bound scope |
| **Business Analyst** | `ProjectBrief` | `UserStory[]` with testable acceptance criteria | invent scope beyond the brief; make technology choices | a story can't be made testable; brief gaps found |
| **Architect** | `ProjectBrief`, `UserStory[]` | `ArchitectureSpec` (stack, components, file layout, key decisions w/ rationale) | write feature code; change scope | requirements force a risky/irreversible choice → human gate |
| **Developer** | one `Ticket` (story + arch + prior gate failures) | code + tests in the workspace (`FileChange[]`) | change architecture; touch files outside ticket scope; skip tests | gate failures persist after N attempts; ticket conflicts with arch |
| **Reviewer** | ticket diff + gate report | `ReviewResult` (approve / request changes w/ reasons) | rewrite the code itself | security-relevant finding → human gate |
| **QA** | increment (all tickets of a sprint) + stories | `QAReport` (per-story accept/reject vs. acceptance criteria) | fix code; water down criteria | acceptance ambiguous; repeated rejects |
| **DevOps** | accepted workspace | deploy report, run script, smoke-test result | change product behavior | smoke test fails; deployment needs credentials/secrets |
| **Retrospective** | full event log + ledger | `Lesson[]` for factory memory | blame; modify project artifacts | — |

The **orchestrator is not a role**: sequencing, gate enforcement, budget checks, attempt
caps, and escalation routing are deterministic workflow code (see tenet 1 in
[00-vision.md](00-vision.md)).

## Hand-over chain for the prototype

```mermaid
sequenceDiagram
    participant C as Customer
    participant PO as Product Owner
    participant BA as Business Analyst
    participant AR as Architect
    participant H as Human gate
    participant DEV as Developer
    participant G as Quality gates (code)
    participant RV as Reviewer
    participant QA as QA
    participant OPS as DevOps
    C->>PO: vague intent
    PO->>C: open questions (only if blocking)
    PO->>BA: ProjectBrief
    BA->>AR: UserStory[] (testable AC)
    AR->>H: ArchitectureSpec
    H-->>AR: approve / reject(reason)
    loop per ticket (fast loop, ≤3 attempts)
        AR->>DEV: Ticket
        DEV->>G: code + tests
        G-->>DEV: pass / failures (verbatim)
        DEV->>RV: passing diff
        RV-->>DEV: approve / request changes
    end
    QA->>C: increment demo + QAReport
    C-->>PO: feedback → next increment or done
    OPS->>C: deployed artifact + smoke report
```

## Contract rules

1. **Typed or failed.** A role's output must parse into its output model. Parse failure =
   activity failure = retry with the validation error appended; never "best effort" pass-through.
2. **Inputs are complete.** A role receives everything it may use in its input payload
   (plus factory memory). No hidden shared scratchpads — if it matters, it's an artifact.
3. **Boundaries are enforced twice.** Stated in the prompt (soft) and checked by the
   orchestrator where cheap (hard): e.g. developer file changes outside the workspace are
   rejected; reviewer cannot edit files because its activity has no write access.
4. **Escalation is a valid output, not a failure.** Every output model carries an optional
   `escalation` field; the workflow routes it (to another role or a human gate). Prompts
   say explicitly: escalate rather than guess.
