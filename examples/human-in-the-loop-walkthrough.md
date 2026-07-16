# Walkthrough: a human-steered project session

A real session transcript (2026-07-15) showing the steering surface. Three
terminals: `temporal server start-dev`, `uv run factory worker`, and this one.

```console
$ uv run factory submit "I want a chatbot" --feedback-wait 300
accepted: project p-457f10
  factory status p-457f10   # live state
  factory gates p-457f10    # approvals waiting on you

# The factory runs intake + discovery, then PARKS on the architecture gate:
$ uv run factory gates p-457f10
g-1 (architecture, open) Approve the proposed architecture? See
artifacts/architecture.json (stack: Python 3.12+ (stdlib only), pytest, ruff)

# Inspect the actual artifact before signing off (it's just a file):
$ cat .factory/projects/p-457f10/artifacts/architecture.json

$ uv run factory approve p-457f10 g-1 --note "stack looks right, ship it"
gate g-1: approved

# Delivery starts. Watch the fast loop do its thing:
$ uv run factory events p-457f10 --tail 6
... developer completed develop_ticket ($0.0950)
... gate gates FAILED
... t-1 attempt 1: gates failed, feeding back
... developer completed develop_ticket ($0.0950)
... gate gates PASSED
... t-1 done after 2 attempt(s), review approved

# React to the increment demo like a customer would:
$ uv run factory feedback p-457f10 "love it - friendlier greetings later"
feedback delivered

$ uv run factory status p-457f10
phase: done · increment 2 · budget $0.52 / $5.00 (ok)
2/2 tickets delivered across 2 increment(s); 1 gate failure(s), 0 escalation(s)
workspace: .factory/projects/p-457f10/workspace

# Use the delivered software:
$ cd .factory/projects/p-457f10/workspace && uv run ./run.sh
Chatterbox ready. Type 'quit' to exit.
```

Other levers, usable at any point:

```console
$ factory pause p-457f10                   # park at the next step boundary
$ vim .factory/projects/p-457f10/artifacts/stories.json   # take over a step
$ factory resume p-457f10                  # next activity reads your edits
$ factory redirect p-457f10 "prefer a class-based design"  # guides next agents
$ factory reject p-457f10 g-2 --note "too complex"         # gates can say no
$ factory ledger p-457f10                  # effort vs. value, per role
$ factory cancel p-457f10                  # graceful; retrospective still runs
```

Everything above also shows up in the Temporal Web UI (http://localhost:8233):
workflow history, child ticket workflows, signals, and queryable state.
