"""Domain models: the typed hand-over contracts between roles and the workflow.

Every payload that crosses a boundary (workflow <-> activity, role <-> role,
process <-> disk) is one of these pydantic models. See docs/02-roles.md.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Economics
# ---------------------------------------------------------------------------


class Usage(BaseModel):
    """Cost of a single LLM call."""

    input_tokens: int = 0
    output_tokens: int = 0
    usd: float = 0.0


class BudgetStatus(StrEnum):
    OK = "ok"
    WARN = "warn"
    EXCEEDED = "exceeded"


class Budget(BaseModel):
    max_usd: float = 5.0
    warn_ratio: float = 0.8
    spent_usd: float = 0.0

    def add(self, usage: Usage) -> None:
        self.spent_usd += usage.usd

    def status(self) -> BudgetStatus:
        if self.spent_usd >= self.max_usd:
            return BudgetStatus.EXCEEDED
        if self.spent_usd >= self.max_usd * self.warn_ratio:
            return BudgetStatus.WARN
        return BudgetStatus.OK


class CostLedgerEntry(BaseModel):
    ts: datetime = Field(default_factory=utcnow)
    project_id: str
    role: str
    task_kind: str
    usage: Usage


# ---------------------------------------------------------------------------
# Escalation (a valid output of any role, never a silent guess)
# ---------------------------------------------------------------------------


class EscalationSeverity(StrEnum):
    QUESTION = "question"  # needs an answer, work can be reshaped
    BLOCKED = "blocked"  # cannot proceed without a decision
    RISK = "risk"  # can proceed but a human should decide


class EscalationRequest(BaseModel):
    reason: str
    severity: EscalationSeverity = EscalationSeverity.BLOCKED
    question: str | None = None


# ---------------------------------------------------------------------------
# Role outputs (hand-over contracts)
# ---------------------------------------------------------------------------


class ProjectBrief(BaseModel):
    """Product Owner output."""

    goal: str
    target_users: str
    in_scope: list[str]
    out_of_scope: list[str]
    assumptions: list[str] = []
    open_questions: list[str] = []
    escalation: EscalationRequest | None = None


class UserStory(BaseModel):
    """Business Analyst output item."""

    id: str
    title: str
    narrative: str  # "As a <user> I want <x> so that <y>"
    acceptance_criteria: list[str]
    priority: int = 1  # 1 = highest


class StoryList(BaseModel):
    stories: list[UserStory]
    escalation: EscalationRequest | None = None


class ArchDecision(BaseModel):
    topic: str
    choice: str
    rationale: str


class ArchitectureSpec(BaseModel):
    """Architect output."""

    stack: list[str]
    components: list[str]  # "name: responsibility"
    file_layout: list[str]  # planned files relative to workspace root
    decisions: list[ArchDecision]
    run_command: str  # how to start the product, relative to workspace
    smoke_probe: str  # stdin line to send the running product
    smoke_expect: str  # substring expected in its response
    escalation: EscalationRequest | None = None


class TicketStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    ESCALATED = "escalated"
    DROPPED = "dropped"


class Ticket(BaseModel):
    id: str
    story_id: str
    title: str
    instructions: str
    status: TicketStatus = TicketStatus.TODO
    attempts: int = 0
    review_rounds: int = 0


class FileChange(BaseModel):
    path: str  # relative to workspace root
    content: str  # full file content (prototype: whole-file writes)


class DeveloperOutput(BaseModel):
    changes: list[FileChange]
    notes: str = ""
    escalation: EscalationRequest | None = None


class ReviewResult(BaseModel):
    approved: bool
    comments: list[str] = []
    escalation: EscalationRequest | None = None


class StoryVerdict(BaseModel):
    story_id: str
    accepted: bool
    reason: str


class QAReport(BaseModel):
    verdicts: list[StoryVerdict]
    escalation: EscalationRequest | None = None

    @property
    def all_accepted(self) -> bool:
        return all(v.accepted for v in self.verdicts)


class Lesson(BaseModel):
    role: str  # which role should receive this lesson
    context: str  # tag, e.g. "python-cli"
    lesson: str
    evidence: str = ""


class LessonList(BaseModel):
    lessons: list[Lesson]
    escalation: EscalationRequest | None = None


# ---------------------------------------------------------------------------
# Gates & verification
# ---------------------------------------------------------------------------


class GateResult(BaseModel):
    name: str  # "pytest" | "ruff" | "smoke"
    passed: bool
    output: str
    duration_s: float = 0.0


class GateReport(BaseModel):
    results: list[GateResult]

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    def failure_summary(self) -> str:
        parts = [f"[{r.name}]\n{r.output}" for r in self.results if not r.passed]
        return "\n\n".join(parts)


class GateKind(StrEnum):
    ARCHITECTURE = "architecture"
    BUDGET = "budget"
    TICKET_ESCALATION = "ticket_escalation"
    TICKET_APPROVAL = "ticket_approval"  # per-project opt-in sign-off on completed tickets
    DEPLOY = "deploy"
    ROLE_ESCALATION = "role_escalation"


class GateStatus(StrEnum):
    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalGate(BaseModel):
    id: str
    kind: GateKind
    subject: str  # human-readable question being decided
    status: GateStatus = GateStatus.OPEN
    resolution_note: str = ""
    resolved_by: str = ""


# ---------------------------------------------------------------------------
# Events (append-only audit log)
# ---------------------------------------------------------------------------


class FactoryEvent(BaseModel):
    ts: datetime = Field(default_factory=utcnow)
    project_id: str
    kind: str  # phase_changed | agent_completed | gate_run | gate_opened | ...
    actor: str  # role name, "workflow", "human", "customer"
    message: str
    data: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# Project state
# ---------------------------------------------------------------------------


class ProjectPhase(StrEnum):
    INTAKE = "intake"
    DISCOVERY = "discovery"
    ARCH_GATE = "arch_gate"
    DELIVERY = "delivery"
    DEPLOY = "deploy"
    RETRO = "retro"
    DONE = "done"
    CANCELLED = "cancelled"


class ProjectConfig(BaseModel):
    """Policy knobs, set at submission time."""

    budget: Budget = Budget()
    auto_approve: bool = False  # demo mode: gates resolve themselves
    require_ticket_approval: bool = False  # every completed ticket waits for human sign-off
    max_dev_attempts: int = 3
    max_review_rounds: int = 2
    max_increments: int = 3
    gate_reminder_seconds: int = 3600
    feedback_wait_seconds: int = 120  # demo window per increment for customer feedback


class ProjectState(BaseModel):
    """Snapshot of a project's control state; mirrored to project.json."""

    id: str
    intent: str
    config: ProjectConfig = ProjectConfig()
    phase: ProjectPhase = ProjectPhase.INTAKE
    paused: bool = False
    increment: int = 0
    brief: ProjectBrief | None = None
    stories: list[UserStory] = []
    architecture: ArchitectureSpec | None = None
    tickets: list[Ticket] = []
    gates: list[ApprovalGate] = []
    feedback: list[str] = []  # customer feedback, newest last
    guidance: list[str] = []  # operator redirects, newest last
    summary: str = ""  # final report when DONE

    def open_gates(self) -> list[ApprovalGate]:
        return [g for g in self.gates if g.status == GateStatus.OPEN]

    def gate(self, gate_id: str) -> ApprovalGate | None:
        return next((g for g in self.gates if g.id == gate_id), None)
