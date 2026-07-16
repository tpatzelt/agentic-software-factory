"""Agent runtime: typed tasks, provider protocol, and the role-execution entry point.

The workflow never talks to an LLM directly; it schedules a `run_agent` activity
whose input is an AgentTask. This module turns that task into a provider call:
role prompt + lessons from factory memory + task payload -> parsed output model.
"""

from __future__ import annotations

import os
from typing import Any, Protocol

from pydantic import BaseModel

from factory.agents.roles.registry import TASKS
from factory.domain.models import Usage
from factory.memory.lessons import relevant_lessons


class AgentTask(BaseModel):
    project_id: str
    role: str
    kind: str  # task kind, keys of roles.registry.TASKS
    payload: dict[str, Any] = {}
    guidance: list[str] = []  # operator redirects / customer feedback to honor


class AgentResult(BaseModel):
    output: dict[str, Any]  # validates against the task kind's output model
    usage: Usage


class LLMProvider(Protocol):
    def complete(
        self,
        *,
        task: AgentTask,
        system: str,
        user: str,
        response_model: type[BaseModel],
    ) -> tuple[BaseModel, Usage]: ...


def get_provider() -> LLMProvider:
    name = os.environ.get("FACTORY_LLM", "scripted")
    if name == "anthropic":
        from factory.agents.providers.anthropic_llm import AnthropicProvider

        return AnthropicProvider()
    if name in ("claude_agent", "claude-agent"):
        from factory.agents.providers.claude_agent import ClaudeAgentProvider

        return ClaudeAgentProvider()
    if name == "deepseek":
        from factory.agents.providers.deepseek_llm import DeepSeekProvider

        return DeepSeekProvider()
    from factory.agents.providers.scripted import ScriptedProvider

    return ScriptedProvider()


def run_role(task: AgentTask) -> AgentResult:
    """Execute one role task through the configured provider. Synchronous;
    called from a Temporal activity (which runs it in a worker thread)."""
    spec = TASKS[task.kind]
    system = spec.system_prompt

    lessons = relevant_lessons(spec.role)
    if lessons:
        lines = "\n".join(f"- ({lesson.context}) {lesson.lesson}" for lesson in lessons)
        system += f"\n\n## Lessons from previous projects\n{lines}"

    user = spec.render_user_prompt(task)
    if task.guidance:
        user += "\n\n## Operator/customer guidance (honor this)\n" + "\n".join(
            f"- {g}" for g in task.guidance
        )

    provider = get_provider()
    parsed, usage = provider.complete(
        task=task, system=system, user=user, response_model=spec.output_model
    )
    return AgentResult(output=parsed.model_dump(), usage=usage)
