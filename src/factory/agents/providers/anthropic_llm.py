"""Claude-backed provider: same contract as the scripted one (ADR-0002).

Uses structured outputs via client.messages.parse() so every role reply is
validated against its pydantic output model at the API boundary. Enabled with
FACTORY_LLM=anthropic (requires ANTHROPIC_API_KEY or an `ant auth` profile).
"""

from __future__ import annotations

import os

from pydantic import BaseModel

from factory.domain.models import Usage

# $/MTok input, output — used to fill the cost ledger
_PRICES = {
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5": (3.0, 15.0),
    "claude-haiku-4-5": (1.0, 5.0),
}
DEFAULT_MODEL = "claude-opus-4-8"


class AnthropicProvider:
    def __init__(self, model: str | None = None):
        import anthropic  # deferred so offline installs never need it at import time

        self._client = anthropic.Anthropic()
        self._model = model or os.environ.get("FACTORY_ANTHROPIC_MODEL", DEFAULT_MODEL)

    def complete(self, *, task, system: str, user: str, response_model: type[BaseModel]):
        response = self._client.messages.parse(
            model=self._model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=response_model,
        )
        if response.stop_reason == "refusal":
            raise RuntimeError(f"model refused task {task.kind} for project {task.project_id}")
        parsed = response.parsed_output
        if parsed is None:
            raise RuntimeError(f"no parseable output for task {task.kind}")

        in_price, out_price = _PRICES.get(self._model, _PRICES[DEFAULT_MODEL])
        usage = Usage(
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            usd=round(
                response.usage.input_tokens * in_price / 1_000_000
                + response.usage.output_tokens * out_price / 1_000_000,
                6,
            ),
        )
        return parsed, usage
