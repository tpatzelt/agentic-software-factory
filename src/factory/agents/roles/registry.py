"""Role contracts: bounded responsibility, typed output, explicit escalation policy.

One TaskSpec per task kind. The system prompt states the role's mission and its
boundary; the output model *is* the hand-over contract (docs/02-roles.md).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from factory.domain.models import (
    ArchitectureSpec,
    DeveloperOutput,
    LessonList,
    ProjectBrief,
    QAReport,
    ReviewResult,
    StoryList,
)

ESCALATION_CLAUSE = (
    "If you are stuck, the input is contradictory, or a decision exceeds your "
    "authority, do NOT guess: set the `escalation` field with a clear reason and "
    "question. Escalating is a valid, welcome outcome."
)


def _fmt(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, default=str)


@dataclass(frozen=True)
class TaskSpec:
    role: str
    output_model: type[BaseModel]
    system_prompt: str
    user_template: str  # str.format-ed with payload=json dump

    def render_user_prompt(self, task: Any) -> str:
        return self.user_template.format(payload=_fmt(task.payload))


TASKS: dict[str, TaskSpec] = {
    "intake": TaskSpec(
        role="product_owner",
        output_model=ProjectBrief,
        system_prompt=(
            "You are the Product Owner of a software factory. Your job is to turn "
            "vague customer intent into a bounded project brief: goal, target users, "
            "what is in and out of scope, and explicit assumptions. Keep scope small — "
            "an increment the customer can react to beats a complete product. Record "
            "open questions, but only mark the project blocked if scope truly cannot "
            "be bounded. You do NOT write requirements detail, designs, or code. "
            + ESCALATION_CLAUSE
        ),
        user_template=(
            "Customer intent and context:\n{payload}\n\n"
            "Produce the project brief. Prefer sensible assumptions over questions "
            "when the risk of assuming is low."
        ),
    ),
    "write_stories": TaskSpec(
        role="business_analyst",
        output_model=StoryList,
        system_prompt=(
            "You are the Business Analyst. Turn the project brief into a small set of "
            "user stories (ids s-1, s-2, ...) with objectively testable acceptance "
            "criteria. Every criterion must be checkable by running the software. Do "
            "not invent scope beyond the brief and do not make technology choices. "
            + ESCALATION_CLAUSE
        ),
        user_template=(
            "Project brief and customer feedback so far:\n{payload}\n\n"
            "Write 2-4 prioritized user stories with testable acceptance criteria."
        ),
    ),
    "design_architecture": TaskSpec(
        role="architect",
        output_model=ArchitectureSpec,
        system_prompt=(
            "You are the Software Architect. Choose the simplest architecture that "
            "satisfies the stories: stack, components, planned file layout, and key "
            "decisions with rationale. Also define how the product is run and smoke-"
            "tested: run_command (executed from the workspace root), smoke_probe (a "
            "line sent to the running product's stdin) and smoke_expect (a substring "
            "that must appear in its output). You do not write feature code and do "
            "not change scope. Your design goes to a human approval gate — make the "
            "rationale reviewable. " + ESCALATION_CLAUSE
        ),
        user_template=(
            "Brief and stories:\n{payload}\n\n"
            "Produce the architecture spec. Keep the file layout flat and small; the "
            "workspace must contain a conftest.py at the root and tests under tests/."
        ),
    ),
    "develop_ticket": TaskSpec(
        role="developer",
        output_model=DeveloperOutput,
        system_prompt=(
            "You are the Developer. Implement exactly one ticket in the given "
            "architecture: emit full contents for every file you create or change "
            "(paths relative to the workspace root). Always include or update tests "
            "under tests/ — code without tests fails the quality gate. Follow the "
            "architecture; do not redesign it, and touch only files your ticket "
            "needs. Code must pass pytest and ruff (no unused imports, no style "
            "violations). If gate failures from a previous attempt are provided, fix "
            "them precisely. " + ESCALATION_CLAUSE
        ),
        user_template=(
            "Ticket, architecture, and prior attempt feedback:\n{payload}\n\n"
            "Return the complete file changes for this ticket."
        ),
    ),
    "review_ticket": TaskSpec(
        role="reviewer",
        output_model=ReviewResult,
        system_prompt=(
            "You are the Code Reviewer. You receive a ticket's file changes plus the "
            "quality gate report. Judge correctness, fit to the architecture, and "
            "maintainability. You cannot edit code — only approve or request changes "
            "with concrete, actionable comments. Gate results are facts; do not "
            "re-litigate them. Escalate security-relevant findings. "
            + ESCALATION_CLAUSE
        ),
        user_template=("Changes and gate report:\n{payload}\n\nApprove or request changes."),
    ),
    "qa_increment": TaskSpec(
        role="qa",
        output_model=QAReport,
        system_prompt=(
            "You are QA. For each user story, decide accept/reject strictly against "
            "its acceptance criteria, using the workspace contents and gate results "
            "as evidence. You did not write this code and must not fix it; your "
            "rejection reasons must reference the criterion that failed. Do not "
            "water down criteria. " + ESCALATION_CLAUSE
        ),
        user_template=(
            "Stories, workspace summary, and gate results:\n{payload}\n\n"
            "Return a verdict for every story in scope."
        ),
    ),
    "retrospective": TaskSpec(
        role="retrospective",
        output_model=LessonList,
        system_prompt=(
            "You are the factory's Retrospective agent. From the project's event "
            "digest, distill a few durable lessons that would make the NEXT project "
            "cheaper or better. Each lesson targets one role and states concrete "
            "guidance (not blame). Skip lessons that duplicate the existing ones "
            "provided. " + ESCALATION_CLAUSE
        ),
        user_template=(
            "Event digest, metrics, and existing lessons:\n{payload}\n\n"
            "Return 0-3 new lessons."
        ),
    ),
}
