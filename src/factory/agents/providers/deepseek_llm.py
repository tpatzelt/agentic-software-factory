"""DeepSeek-backed provider: same contract as the others (ADR-0002).

DeepSeek exposes an OpenAI-compatible chat-completions API. Structured outputs
are enforced by sending the role's pydantic JSON schema in the prompt together
with JSON mode (response_format json_object), then validating the reply against
the output model. Enabled with FACTORY_LLM=deepseek (requires DEEPSEEK_API_KEY).
"""

from __future__ import annotations

import json
import os

import httpx
from pydantic import BaseModel

from factory.domain.models import Usage

# $/MTok input (cache miss), output — used to fill the cost ledger
_PRICES = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
}
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_BASE_URL = "https://api.deepseek.com"

_JSON_INSTRUCTIONS = (
    "\n\n## Output format\n"
    "Reply with a single JSON object that validates against this JSON schema — "
    "no prose, no markdown fences:\n{schema}"
)


class DeepSeekProvider:
    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        http_client: httpx.Client | None = None,
    ):
        self._api_key = api_key or os.environ.get("DEEPSEEK_API_KEY")
        if not self._api_key:
            raise RuntimeError("FACTORY_LLM=deepseek requires DEEPSEEK_API_KEY")
        self._model = model or os.environ.get("FACTORY_DEEPSEEK_MODEL", DEFAULT_MODEL)
        self._base_url = (
            base_url or os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL)
        ).rstrip("/")
        self._http = http_client or httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0))

    def complete(self, *, task, system: str, user: str, response_model: type[BaseModel]):
        schema = json.dumps(response_model.model_json_schema(), indent=2)
        response = self._http.post(
            f"{self._base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._model,
                "messages": [
                    {
                        "role": "system",
                        "content": system + _JSON_INSTRUCTIONS.format(schema=schema),
                    },
                    {"role": "user", "content": user},
                ],
                "response_format": {"type": "json_object"},
                "max_tokens": 8192,
            },
        )
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        parsed = response_model.model_validate_json(content)

        usage = data.get("usage", {})
        tokens_in = usage.get("prompt_tokens", 0)
        tokens_out = usage.get("completion_tokens", 0)
        in_price, out_price = _PRICES.get(self._model, _PRICES[DEFAULT_MODEL])
        return parsed, Usage(
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            usd=round(tokens_in * in_price / 1_000_000 + tokens_out * out_price / 1_000_000, 6),
        )
