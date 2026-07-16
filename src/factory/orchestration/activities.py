"""Temporal activities: every side effect of the factory lives here.

Workflows stay deterministic; activities touch the LLM provider, the file
store, subprocesses (gates), and wall-clock time. All payloads are pydantic
models (serialized via the pydantic data converter).
"""

from __future__ import annotations

from pydantic import BaseModel
from temporalio import activity

from factory.agents.base import AgentResult, AgentTask, run_role
from factory.artifacts.store import ProjectStore
from factory.domain.models import (
    CostLedgerEntry,
    FactoryEvent,
    FileChange,
    GateReport,
    Lesson,
    ProjectState,
)
from factory.gates import quality
from factory.memory import lessons as memory


class EventInput(BaseModel):
    project_id: str
    kind: str
    actor: str
    message: str
    data: dict = {}


class ArtifactInput(BaseModel):
    project_id: str
    path: str  # relative to the project's artifacts/ dir
    content: str


class ChangesInput(BaseModel):
    project_id: str
    changes: list[FileChange]
    commit_message: str


class DeployInput(BaseModel):
    project_id: str
    run_command: str
    smoke_probe: str
    smoke_expect: str


class LessonsInput(BaseModel):
    lessons: list[Lesson]


@activity.defn
def init_project(state: ProjectState) -> None:
    store = ProjectStore(state.id)
    store.ensure()
    store.save_state(state)


@activity.defn
def save_snapshot(state: ProjectState) -> None:
    ProjectStore(state.id).save_state(state)


@activity.defn
def record_event(event_input: EventInput) -> None:
    ProjectStore(event_input.project_id).append_event(
        FactoryEvent(
            project_id=event_input.project_id,
            kind=event_input.kind,
            actor=event_input.actor,
            message=event_input.message,
            data=event_input.data,
        )
    )


@activity.defn
def run_agent(task: AgentTask) -> AgentResult:
    """One role, one task: prompt -> provider -> validated output + cost."""
    result = run_role(task)
    store = ProjectStore(task.project_id)
    store.append_ledger(
        CostLedgerEntry(
            project_id=task.project_id, role=task.role, task_kind=task.kind, usage=result.usage
        )
    )
    store.append_event(
        FactoryEvent(
            project_id=task.project_id,
            kind="agent_completed",
            actor=task.role,
            message=f"{task.role} completed {task.kind} (${result.usage.usd:.4f})",
            data={"kind": task.kind, "usd": result.usage.usd},
        )
    )
    return result


@activity.defn
def write_artifact(artifact: ArtifactInput) -> None:
    ProjectStore(artifact.project_id).write_artifact(artifact.path, artifact.content)


@activity.defn
def apply_changes(changes_input: ChangesInput) -> list[str]:
    store = ProjectStore(changes_input.project_id)
    written = store.apply_changes(changes_input.changes)
    store.commit(changes_input.commit_message)
    return written


@activity.defn
def run_ticket_gates(project_id: str) -> GateReport:
    store = ProjectStore(project_id)
    report = run_and_persist_gates(store, quality.run_code_gates(store.workspace), "gate")
    return report


@activity.defn
def run_deploy_gates(deploy: DeployInput) -> GateReport:
    store = ProjectStore(deploy.project_id)
    report = quality.run_deploy_gates(
        store.workspace, deploy.run_command, deploy.smoke_probe, deploy.smoke_expect
    )
    return run_and_persist_gates(store, report, "deploy")


@activity.defn
def save_lessons(lessons_input: LessonsInput) -> None:
    memory.append_lessons(lessons_input.lessons)


@activity.defn
def load_existing_lessons() -> list[Lesson]:
    return memory.load_lessons()


def run_and_persist_gates(store: ProjectStore, report: GateReport, prefix: str) -> GateReport:
    """Persist a gate report and mirror it into the audit log."""
    seq = len(list(store.reports.glob(f"{prefix}-*.json"))) + 1
    store.write_artifact(f"reports/{prefix}-{seq:03d}.json", report.model_dump_json(indent=2))
    store.append_event(
        FactoryEvent(
            project_id=store.project_id,
            kind="gate_run",
            actor="workflow",
            message=f"{prefix} gates {'PASSED' if report.passed else 'FAILED'}",
            data={
                "results": {r.name: r.passed for r in report.results},
                "report": f"reports/{prefix}-{seq:03d}.json",
            },
        )
    )
    return report


ALL_ACTIVITIES = [
    init_project,
    save_snapshot,
    record_event,
    run_agent,
    write_artifact,
    apply_changes,
    run_ticket_gates,
    run_deploy_gates,
    save_lessons,
    load_existing_lessons,
]
