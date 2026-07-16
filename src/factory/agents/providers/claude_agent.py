"""Claude Agent SDK provider: roles run on the Claude Code harness (ADR-0002).

Uses the `claude-agent-sdk` package, which drives the locally installed Claude
Code CLI. Each role task becomes one agent query with a structured-output
schema, so replies still validate against the role's pydantic contract. Enabled
with FACTORY_LLM=claude_agent (requires the `claude` CLI and its credentials —
an `ANTHROPIC_API_KEY` or a `claude /login` session).
"""

from __future__ import annotations

import asyncio
import os

from pydantic import BaseModel

from factory.domain.models import Usage


class ClaudeAgentProvider:
    def __init__(self, model: str | None = None):
        # deferred so offline installs never need the SDK at import time
        from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

        self._query = query
        self._options_cls = ClaudeAgentOptions
        self._result_cls = ResultMessage
        self._model = model or os.environ.get("FACTORY_CLAUDE_AGENT_MODEL")

    def complete(self, *, task, system: str, user: str, response_model: type[BaseModel]):
        result = asyncio.run(self._run(system=system, user=user, response_model=response_model))
        if result is None or result.is_error:
            detail = getattr(result, "result", "no result message")
            raise RuntimeError(f"claude agent failed task {task.kind}: {detail}")

        if result.structured_output is not None:
            parsed = response_model.model_validate(result.structured_output)
        else:
            parsed = response_model.model_validate_json(result.result or "")

        usage = result.usage or {}
        return parsed, Usage(
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            usd=round(result.total_cost_usd or 0.0, 6),
        )

    async def _run(self, *, system: str, user: str, response_model: type[BaseModel]):
        options = self._options_cls(
            system_prompt=system,
            model=self._model,
            tools=[],  # roles hand over typed artifacts; the workflow applies side effects
            max_turns=1,
            output_format={"type": "json_schema", "schema": response_model.model_json_schema()},
        )
        final = None
        async for message in self._query(prompt=user, options=options):
            if isinstance(message, self._result_cls):
                final = message
        return final
