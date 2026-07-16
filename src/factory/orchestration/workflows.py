"""Temporal workflows: the deterministic control plane of the factory.

ProjectWorkflow drives the phases and the slow/medium loops; TicketWorkflow is
the fast loop (develop <-> verify). All judgment lives in activities (agents);
all sequencing, gating, budget enforcement, and attempt caps live here — an
agent cannot skip a gate or outspend the budget by being persuasive.

Human steering surface (docs/03-loops-and-lifecycle.md):
  signals: pause, resume, redirect, customer_feedback, approve, cancel
  queries: status, open_gates
"""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from pydantic import BaseModel

    from factory.agents.base import AgentTask
    from factory.domain.models import (
        ApprovalGate,
        ArchitectureSpec,
        BudgetStatus,
        DeveloperOutput,
        GateKind,
        GateStatus,
        LessonList,
        ProjectBrief,
        ProjectConfig,
        ProjectPhase,
        ProjectState,
        QAReport,
        ReviewResult,
        StoryList,
        Ticket,
        TicketStatus,
        UserStory,
    )
    from factory.orchestration import activities as acts

AGENT_OPTS = dict(
    start_to_close_timeout=timedelta(minutes=5),
    retry_policy=RetryPolicy(maximum_attempts=3, initial_interval=timedelta(seconds=2)),
)
GATE_OPTS = dict(
    start_to_close_timeout=timedelta(minutes=3),
    retry_policy=RetryPolicy(maximum_attempts=2),
)
IO_OPTS = dict(
    start_to_close_timeout=timedelta(seconds=60),
    retry_policy=RetryPolicy(maximum_attempts=3),
)


class GateDecision(BaseModel):
    gate_id: str
    approved: bool
    note: str = ""
    by: str = "human"


class TicketInput(BaseModel):
    project_id: str
    ticket: Ticket
    story: UserStory
    architecture: ArchitectureSpec
    config: ProjectConfig
    guidance: list[str] = []


class TicketResult(BaseModel):
    ticket: Ticket
    passed: bool
    spent_usd: float = 0.0
    gate_failures: int = 0
    failure_reason: str = ""


class _Cancelled(Exception):
    pass


# ---------------------------------------------------------------------------
# Fast loop: one ticket = develop -> gates -> (feedback) -> review
# ---------------------------------------------------------------------------


@workflow.defn
class TicketWorkflow:
    @workflow.run
    async def run(self, inp: TicketInput) -> TicketResult:
        ticket = inp.ticket.model_copy()
        ticket.status = TicketStatus.IN_PROGRESS
        spent = 0.0
        gate_failures = 0
        gate_feedback = ""
        review_comments: list[str] = []

        while ticket.attempts < inp.config.max_dev_attempts:
            ticket.attempts += 1
            payload = {
                "ticket": ticket.model_dump(),
                "story": inp.story.model_dump(),
                "architecture": inp.architecture.model_dump(),
                "gate_failures": gate_feedback,
                "review_comments": review_comments,
            }
            result = await workflow.execute_activity(
                acts.run_agent,
                AgentTask(
                    project_id=inp.project_id,
                    role="developer",
                    kind="develop_ticket",
                    payload=payload,
                    guidance=inp.guidance,
                ),
                **AGENT_OPTS,
            )
            spent += result.usage.usd
            dev = DeveloperOutput.model_validate(result.output)
            if dev.escalation:
                ticket.status = TicketStatus.ESCALATED
                return TicketResult(
                    ticket=ticket,
                    passed=False,
                    spent_usd=spent,
                    gate_failures=gate_failures,
                    failure_reason=f"developer escalated: {dev.escalation.reason}",
                )

            await workflow.execute_activity(
                acts.apply_changes,
                acts.ChangesInput(
                    project_id=inp.project_id,
                    changes=dev.changes,
                    commit_message=f"{ticket.id}: {ticket.title} (attempt {ticket.attempts})",
                ),
                **IO_OPTS,
            )
            report = await workflow.execute_activity(
                acts.run_ticket_gates, inp.project_id, **GATE_OPTS
            )
            if not report.passed:
                gate_failures += 1
                gate_feedback = report.failure_summary()
                review_comments = []
                await self._event(
                    inp.project_id,
                    f"{ticket.id} attempt {ticket.attempts}: gates failed, feeding back",
                )
                continue

            review_res = await workflow.execute_activity(
                acts.run_agent,
                AgentTask(
                    project_id=inp.project_id,
                    role="reviewer",
                    kind="review_ticket",
                    payload={
                        "ticket": ticket.model_dump(),
                        "changes": [c.model_dump() for c in dev.changes],
                        "gate_report": [r.model_dump() for r in report.results],
                    },
                ),
                **AGENT_OPTS,
            )
            spent += review_res.usage.usd
            review = ReviewResult.model_validate(review_res.output)
            if review.approved:
                ticket.status = TicketStatus.DONE
                await self._event(
                    inp.project_id,
                    f"{ticket.id} done after {ticket.attempts} attempt(s), review approved",
                )
                return TicketResult(
                    ticket=ticket, passed=True, spent_usd=spent, gate_failures=gate_failures
                )

            ticket.review_rounds += 1
            if ticket.review_rounds > inp.config.max_review_rounds:
                break
            gate_feedback = ""
            review_comments = review.comments
            await self._event(
                inp.project_id, f"{ticket.id}: reviewer requested changes, feeding back"
            )

        ticket.status = TicketStatus.ESCALATED
        return TicketResult(
            ticket=ticket,
            passed=False,
            spent_usd=spent,
            gate_failures=gate_failures,
            failure_reason=(
                f"exhausted {ticket.attempts} attempts / {ticket.review_rounds} review rounds; "
                f"last gate output:\n{gate_feedback[:1000]}"
            ),
        )

    async def _event(self, project_id: str, message: str) -> None:
        await workflow.execute_activity(
            acts.record_event,
            acts.EventInput(
                project_id=project_id, kind="ticket_progress", actor="workflow", message=message
            ),
            **IO_OPTS,
        )


# ---------------------------------------------------------------------------
# Slow/medium loops: the project
# ---------------------------------------------------------------------------


@workflow.defn
class ProjectWorkflow:
    def __init__(self) -> None:
        self.state: ProjectState | None = None
        self._cancelled = False
        self._gate_seq = 0
        self._child_seq = 0
        self._budget_warned = False
        self.gate_failures_total = 0
        self.escalations_total = 0

    # -- signals ------------------------------------------------------------

    @workflow.signal
    def pause(self) -> None:
        if self.state:
            self.state.paused = True

    @workflow.signal
    def resume(self) -> None:
        if self.state:
            self.state.paused = False

    @workflow.signal
    def cancel_project(self) -> None:
        self._cancelled = True

    @workflow.signal
    def redirect(self, text: str) -> None:
        if self.state:
            self.state.guidance.append(text)

    @workflow.signal
    def customer_feedback(self, text: str) -> None:
        if self.state:
            self.state.feedback.append(text)

    @workflow.signal
    def set_ticket_approval(self, enabled: bool) -> None:
        """Toggle whether every completed ticket needs human sign-off."""
        if self.state:
            self.state.config.require_ticket_approval = enabled

    @workflow.signal
    def approve(self, decision: GateDecision) -> None:
        if not self.state:
            return
        gate = self.state.gate(decision.gate_id)
        if gate and gate.status == GateStatus.OPEN:
            gate.status = GateStatus.APPROVED if decision.approved else GateStatus.REJECTED
            gate.resolution_note = decision.note
            gate.resolved_by = decision.by

    # -- queries --------------------------------------------------------------

    @workflow.query
    def status(self) -> ProjectState | None:
        return self.state

    @workflow.query
    def open_gates(self) -> list[ApprovalGate]:
        return self.state.open_gates() if self.state else []

    # -- main -----------------------------------------------------------------

    @workflow.run
    async def run(self, state: ProjectState) -> ProjectState:
        self.state = state
        await workflow.execute_activity(acts.init_project, state, **IO_OPTS)
        await self._event("phase_changed", "workflow", "project accepted: intake starting")
        try:
            await self._intake()
            await self._discovery()
            await self._architecture_gate()
            await self._delivery()
            await self._deploy()
        except _Cancelled:
            self.state.phase = ProjectPhase.CANCELLED
            await self._event("phase_changed", "workflow", "project cancelled")
        await self._retrospective()
        if self.state.phase != ProjectPhase.CANCELLED:
            self.state.phase = ProjectPhase.DONE
            self.state.summary = self._summary()
            await self._event("phase_changed", "workflow", "project DONE: " + self.state.summary)
        await self._snapshot()
        return self.state

    # -- phases -----------------------------------------------------------------

    async def _intake(self) -> None:
        await self._enter(ProjectPhase.INTAKE)
        result = await self._agent(
            "product_owner",
            "intake",
            {"intent": self.state.intent, "customer_feedback": self.state.feedback},
        )
        self.state.brief = ProjectBrief.model_validate(result.output)
        await self._artifact("brief.json", self.state.brief.model_dump_json(indent=2))
        if self.state.brief.escalation:
            await self._gate(
                GateKind.ROLE_ESCALATION,
                f"Product Owner is blocked: {self.state.brief.escalation.reason} "
                f"Question: {self.state.brief.escalation.question or '-'} "
                "(approve = customer answered via feedback/redirect; reject = cancel project)",
                on_reject="cancel",
            )

    async def _discovery(self) -> None:
        await self._enter(ProjectPhase.DISCOVERY)
        result = await self._agent(
            "business_analyst",
            "write_stories",
            {"brief": self.state.brief.model_dump(), "customer_feedback": self.state.feedback},
        )
        stories = StoryList.model_validate(result.output)
        self.state.stories = stories.stories
        await self._artifact("stories.json", stories.model_dump_json(indent=2))

    async def _architecture_gate(self) -> None:
        await self._enter(ProjectPhase.ARCH_GATE)
        rejection_note = ""
        while True:
            payload = {
                "brief": self.state.brief.model_dump(),
                "stories": [s.model_dump() for s in self.state.stories],
            }
            guidance_extra = (
                [f"Previous proposal rejected: {rejection_note}"] if rejection_note else []
            )
            result = await self._agent(
                "architect", "design_architecture", payload, extra_guidance=guidance_extra
            )
            self.state.architecture = ArchitectureSpec.model_validate(result.output)
            await self._artifact(
                "architecture.json", self.state.architecture.model_dump_json(indent=2)
            )
            gate = await self._gate(
                GateKind.ARCHITECTURE,
                "Approve the proposed architecture? See artifacts/architecture.json "
                f"(stack: {', '.join(self.state.architecture.stack)})",
                on_reject=None,
            )
            if gate.status == GateStatus.APPROVED:
                return
            rejection_note = gate.resolution_note or "no reason given"
            await self._event(
                "gate_resolved", "human", f"architecture rejected: {rejection_note}; redesigning"
            )

    async def _delivery(self) -> None:
        await self._enter(ProjectPhase.DELIVERY)
        priorities = sorted({s.priority for s in self.state.stories})
        for priority in priorities[: self.state.config.max_increments]:
            self.state.increment += 1
            batch = [s for s in self.state.stories if s.priority == priority]
            await self._event(
                "increment_started",
                "workflow",
                f"increment {self.state.increment}: {[s.id for s in batch]}",
            )
            done_stories = await self._run_tickets(batch)
            await self._qa_and_demo(batch, done_stories)

    async def _run_tickets(self, batch: list[UserStory]) -> set[str]:
        done: set[str] = set()
        for story in batch:
            await self._checkpoint()
            ticket = Ticket(
                id=f"t-{story.id.split('-')[-1]}",
                story_id=story.id,
                title=story.title,
                instructions=(
                    f"Implement story {story.id} ({story.title}) so that every acceptance "
                    f"criterion holds: {story.acceptance_criteria}"
                ),
            )
            self.state.tickets = [t for t in self.state.tickets if t.id != ticket.id] + [ticket]
            await self._artifact(f"tickets/{ticket.id}.json", ticket.model_dump_json(indent=2))
            ticket.status = TicketStatus.IN_PROGRESS  # visible on the board while the child runs
            await self._snapshot()
            result = await self._run_ticket_child(ticket, story, self.state.guidance)
            if not result.passed:
                self.escalations_total += 1
                gate = await self._gate(
                    GateKind.TICKET_ESCALATION,
                    f"Ticket {ticket.id} is stuck: {result.failure_reason[:300]} "
                    "(approve = retry with your note as guidance; reject = drop the ticket)",
                    on_reject=None,
                )
                if gate.status == GateStatus.APPROVED:
                    retry_guidance = self.state.guidance + (
                        [f"Human guidance for retry: {gate.resolution_note}"]
                        if gate.resolution_note
                        else []
                    )
                    result = await self._run_ticket_child(result.ticket, story, retry_guidance)
            if result.passed and self.state.config.require_ticket_approval:
                result = await self._ticket_approval(result, story)
            self._absorb_ticket(result)
            if result.passed:
                done.add(story.id)
            else:
                await self._event(
                    "ticket_status", "workflow", f"{ticket.id} dropped after escalation"
                )
        return done

    async def _ticket_approval(self, result: TicketResult, story: UserStory) -> TicketResult:
        """Per-project policy: a completed ticket waits for human sign-off.

        Approve = accept the work. Reject = send it back to the developer with
        the note as guidance, then ask again; bounded by max_review_rounds.
        """
        for _ in range(self.state.config.max_review_rounds + 1):
            gate = await self._gate(
                GateKind.TICKET_APPROVAL,
                f"Ticket {result.ticket.id} completed: {result.ticket.title}. "
                "Review the workspace changes. "
                "(approve = accept the work; reject = send back to the developer "
                "with your note as guidance)",
                on_reject=None,
            )
            if gate.status == GateStatus.APPROVED:
                return result
            note = gate.resolution_note or "no reason given"
            await self._event(
                "ticket_status", "human", f"{result.ticket.id} sent back for rework: {note}"
            )
            rework = result.ticket.model_copy(
                update={"status": TicketStatus.TODO, "attempts": 0, "review_rounds": 0}
            )
            spent_so_far = result.spent_usd
            result = await self._run_ticket_child(
                rework, story, self.state.guidance + [f"Human rejected the previous work: {note}"]
            )
            result.spent_usd += spent_so_far
            if not result.passed:
                return result
        result.ticket.status = TicketStatus.DROPPED
        result.passed = False
        result.failure_reason = "human rejected the ticket in every approval round"
        return result

    async def _run_ticket_child(
        self, ticket: Ticket, story: UserStory, guidance: list[str]
    ) -> TicketResult:
        self._child_seq += 1
        result: TicketResult = await workflow.execute_child_workflow(
            TicketWorkflow.run,
            TicketInput(
                project_id=self.state.id,
                ticket=ticket,
                story=story,
                architecture=self.state.architecture,
                config=self.state.config,
                guidance=guidance,
            ),
            id=f"{workflow.info().workflow_id}-{ticket.id}-r{self._child_seq}",
        )
        return result

    def _absorb_ticket(self, result: TicketResult) -> None:
        self.state.config.budget.spent_usd += result.spent_usd
        self.gate_failures_total += result.gate_failures
        self.state.tickets = [
            result.ticket if t.id == result.ticket.id else t for t in self.state.tickets
        ]

    async def _qa_and_demo(self, batch: list[UserStory], done_stories: set[str]) -> None:
        gates_passed = all(s.id in done_stories for s in batch)
        result = await self._agent(
            "qa",
            "qa_increment",
            {
                "stories": [s.model_dump() for s in batch],
                "gates_passed": gates_passed,
                "workspace_files": self.state.architecture.file_layout,
            },
        )
        qa = QAReport.model_validate(result.output)
        await self._artifact(
            f"reports/qa-increment-{self.state.increment}.json", qa.model_dump_json(indent=2)
        )
        accepted = [v.story_id for v in qa.verdicts if v.accepted]
        rejected = [v for v in qa.verdicts if not v.accepted]
        await self._event(
            "qa_verdict",
            "qa",
            f"increment {self.state.increment}: accepted {accepted or 'none'}"
            + (f", rejected {[v.story_id for v in rejected]}" if rejected else ""),
        )
        if rejected:
            self.escalations_total += 1
            await self._gate(
                GateKind.ROLE_ESCALATION,
                f"QA rejected stories {[v.story_id for v in rejected]}: "
                f"{'; '.join(v.reason for v in rejected)[:300]} "
                "(approve = accept as-is and continue; reject = cancel project)",
                on_reject="cancel",
            )

        # increment demo: the customer reacts to working software, not a status mail
        await self._event(
            "increment_demo",
            "workflow",
            f"increment {self.state.increment} demo ready: run the workspace "
            f"({self.state.architecture.run_command}). Send feedback with "
            "`factory feedback`.",
        )
        if not self.state.config.auto_approve:
            before = len(self.state.feedback)
            try:
                await workflow.wait_condition(
                    lambda: len(self.state.feedback) > before or self._cancelled,
                    timeout=timedelta(seconds=self.state.config.feedback_wait_seconds),
                )
            except TimeoutError:
                await self._event(
                    "feedback_window_closed", "workflow", "no customer feedback; continuing"
                )
        await self._snapshot()

    async def _deploy(self) -> None:
        await self._enter(ProjectPhase.DEPLOY)
        arch = self.state.architecture
        while True:
            report = await workflow.execute_activity(
                acts.run_deploy_gates,
                acts.DeployInput(
                    project_id=self.state.id,
                    run_command=arch.run_command,
                    smoke_probe=arch.smoke_probe,
                    smoke_expect=arch.smoke_expect,
                ),
                **GATE_OPTS,
            )
            if report.passed:
                await self._event(
                    "deployed",
                    "devops",
                    f"deployed: workspace verified end-to-end; run with `{arch.run_command}` "
                    "in the project workspace",
                )
                return
            self.gate_failures_total += 1
            gate = await self._gate(
                GateKind.DEPLOY,
                f"Deployment smoke test failed: {report.failure_summary()[:300]} "
                "(approve = retry; reject = cancel project)",
                on_reject="cancel",
            )
            if gate.status != GateStatus.APPROVED:
                raise _Cancelled()

    async def _retrospective(self) -> None:
        await self._enter(ProjectPhase.RETRO)
        existing = await workflow.execute_activity(acts.load_existing_lessons, **IO_OPTS)
        result = await self._agent(
            "retrospective",
            "retrospective",
            {
                "gate_failures": self.gate_failures_total,
                "escalations": self.escalations_total,
                "spent_usd": round(self.state.config.budget.spent_usd, 4),
                "budget_usd": self.state.config.budget.max_usd,
                "feedback": self.state.feedback,
                "tickets": [t.model_dump() for t in self.state.tickets],
                "existing_lessons": [lesson.model_dump() for lesson in existing],
                "projects_seen": len({lesson.evidence for lesson in existing}),
            },
        )
        lessons = LessonList.model_validate(result.output)
        if lessons.lessons:
            await workflow.execute_activity(
                acts.save_lessons, acts.LessonsInput(lessons=lessons.lessons), **IO_OPTS
            )
        await self._event(
            "retrospective",
            "retrospective",
            f"{len(lessons.lessons)} lesson(s) added to factory memory",
        )

    # -- machinery ---------------------------------------------------------------

    async def _enter(self, phase: ProjectPhase) -> None:
        await self._checkpoint()
        self.state.phase = phase
        await self._event("phase_changed", "workflow", f"phase -> {phase.value}")
        await self._snapshot()

    async def _checkpoint(self) -> None:
        """Pause/cancel point between steps; parking here is durable and free."""
        if self._cancelled:
            raise _Cancelled()
        if self.state.paused:
            await self._event("paused", "human", "project paused; waiting for resume")
            await workflow.wait_condition(lambda: not self.state.paused or self._cancelled)
            if self._cancelled:
                raise _Cancelled()
            await self._event("resumed", "human", "project resumed")

    async def _agent(
        self,
        role: str,
        kind: str,
        payload: dict,
        extra_guidance: list[str] | None = None,
    ):
        await self._checkpoint()
        await self._check_budget()
        result = await workflow.execute_activity(
            acts.run_agent,
            AgentTask(
                project_id=self.state.id,
                role=role,
                kind=kind,
                payload=payload,
                guidance=self.state.guidance + (extra_guidance or []),
            ),
            **AGENT_OPTS,
        )
        self.state.config.budget.add(result.usage)
        await self._snapshot()
        return result

    async def _check_budget(self) -> None:
        budget = self.state.config.budget
        status = budget.status()
        if status == BudgetStatus.WARN and not self._budget_warned:
            self._budget_warned = True
            await self._event(
                "budget_warning",
                "workflow",
                f"budget at {budget.spent_usd:.2f}/{budget.max_usd:.2f} USD",
            )
        elif status == BudgetStatus.EXCEEDED:
            gate = await self._gate(
                GateKind.BUDGET,
                f"Budget exceeded ({budget.spent_usd:.2f}/{budget.max_usd:.2f} USD). "
                "(approve = double the budget; reject = cancel project)",
                on_reject="cancel",
            )
            if gate.status == GateStatus.APPROVED:
                budget.max_usd *= 2
                self._budget_warned = False
                await self._event(
                    "budget_raised", "human", f"budget raised to {budget.max_usd:.2f} USD"
                )

    async def _gate(
        self, kind: GateKind, subject: str, on_reject: str | None
    ) -> ApprovalGate:
        """Open an approval gate and park until a human (or auto policy) resolves it."""
        self._gate_seq += 1
        gate = ApprovalGate(id=f"g-{self._gate_seq}", kind=kind, subject=subject)
        self.state.gates.append(gate)
        await self._event("gate_opened", "workflow", f"[{gate.id}] {subject}", {"kind": kind})
        await self._snapshot()

        if self.state.config.auto_approve:
            gate.status = GateStatus.APPROVED
            gate.resolved_by = "policy:auto_approve"
        while gate.status == GateStatus.OPEN:
            try:
                await workflow.wait_condition(
                    lambda: gate.status != GateStatus.OPEN or self._cancelled,
                    timeout=timedelta(seconds=self.state.config.gate_reminder_seconds),
                )
            except TimeoutError:
                await self._event(
                    "gate_reminder", "workflow", f"[{gate.id}] still waiting: {subject[:120]}"
                )
            if self._cancelled:
                raise _Cancelled()

        await self._event(
            "gate_resolved",
            gate.resolved_by or "human",
            f"[{gate.id}] {gate.status.value}"
            + (f": {gate.resolution_note}" if gate.resolution_note else ""),
        )
        await self._snapshot()
        if gate.status == GateStatus.REJECTED and on_reject == "cancel":
            raise _Cancelled()
        return gate

    async def _event(self, kind: str, actor: str, message: str, data: dict | None = None) -> None:
        await workflow.execute_activity(
            acts.record_event,
            acts.EventInput(
                project_id=self.state.id,
                kind=kind,
                actor=actor,
                message=message,
                data=data or {},
            ),
            **IO_OPTS,
        )

    async def _artifact(self, path: str, content: str) -> None:
        await workflow.execute_activity(
            acts.write_artifact,
            acts.ArtifactInput(project_id=self.state.id, path=path, content=content),
            **IO_OPTS,
        )

    async def _snapshot(self) -> None:
        await workflow.execute_activity(acts.save_snapshot, self.state, **IO_OPTS)

    def _summary(self) -> str:
        done = sum(1 for t in self.state.tickets if t.status == TicketStatus.DONE)
        budget = self.state.config.budget
        return (
            f"{done}/{len(self.state.tickets)} tickets delivered across "
            f"{self.state.increment} increment(s); spent ${budget.spent_usd:.2f} of "
            f"${budget.max_usd:.2f}; {self.gate_failures_total} gate failure(s), "
            f"{self.escalations_total} escalation(s)."
        )
