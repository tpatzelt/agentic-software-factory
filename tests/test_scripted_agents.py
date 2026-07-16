"""Every scripted role output must satisfy its hand-over contract (output model),
and the scripted developer's code must pass the real quality gates."""

from factory.agents.base import AgentTask, run_role
from factory.artifacts.store import ProjectStore
from factory.domain.models import (
    ArchitectureSpec,
    DeveloperOutput,
    Lesson,
    ProjectBrief,
    QAReport,
    StoryList,
)
from factory.gates.quality import run_code_gates
from factory.memory.lessons import append_lessons, relevant_lessons


def run(kind: str, role: str, payload: dict):
    return run_role(AgentTask(project_id="p-x", role=role, kind=kind, payload=payload))


def test_intake_produces_brief():
    result = run("intake", "product_owner", {"intent": "I want a chatbot"})
    brief = ProjectBrief.model_validate(result.output)
    assert "chatbot" in brief.goal
    assert brief.in_scope and brief.out_of_scope
    assert result.usage.usd > 0


def test_stories_are_testable():
    result = run("write_stories", "business_analyst", {"brief": {}})
    stories = StoryList.model_validate(result.output)
    assert len(stories.stories) >= 2
    assert all(s.acceptance_criteria for s in stories.stories)


def test_architecture_defines_smoke():
    result = run("design_architecture", "architect", {})
    arch = ArchitectureSpec.model_validate(result.output)
    assert arch.run_command and arch.smoke_probe and arch.smoke_expect


def test_developer_buggy_then_fixed(monkeypatch):
    monkeypatch.setenv("FACTORY_SCRIPTED_BUGGY", "1")
    store = ProjectStore("p-x")
    store.ensure()

    first = DeveloperOutput.model_validate(
        run(
            "develop_ticket",
            "developer",
            {"ticket": {"story_id": "s-1"}, "gate_failures": ""},
        ).output
    )
    store.apply_changes(first.changes)
    report = run_code_gates(store.workspace)
    assert not report.passed  # planted lint bug

    second = DeveloperOutput.model_validate(
        run(
            "develop_ticket",
            "developer",
            {"ticket": {"story_id": "s-1"}, "gate_failures": report.failure_summary()},
        ).output
    )
    store.apply_changes(second.changes)
    assert run_code_gates(store.workspace).passed


def test_qa_rejects_when_gates_fail():
    stories = [{"id": "s-1"}, {"id": "s-2"}]
    ok = QAReport.model_validate(
        run("qa_increment", "qa", {"stories": stories, "gates_passed": True}).output
    )
    assert ok.all_accepted
    bad = QAReport.model_validate(
        run("qa_increment", "qa", {"stories": stories, "gates_passed": False}).output
    )
    assert not bad.all_accepted


def test_lessons_roundtrip_and_injection():
    append_lessons(
        [Lesson(role="developer", context="python-cli", lesson="always run imports check")]
    )
    got = relevant_lessons("developer")
    assert len(got) == 1
    assert relevant_lessons("architect") == []
