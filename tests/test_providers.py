"""Provider selection and the DeepSeek provider (against a mock HTTP transport)."""

import json

import httpx
import pytest

from factory.agents.base import get_provider
from factory.agents.providers.deepseek_llm import DeepSeekProvider
from factory.agents.providers.scripted import ScriptedProvider
from factory.domain.models import ReviewResult


def test_default_provider_is_scripted(monkeypatch):
    monkeypatch.delenv("FACTORY_LLM", raising=False)
    assert isinstance(get_provider(), ScriptedProvider)


def test_deepseek_selected_by_env(monkeypatch):
    monkeypatch.setenv("FACTORY_LLM", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    assert isinstance(get_provider(), DeepSeekProvider)


def test_claude_agent_selected_by_env(monkeypatch):
    monkeypatch.setenv("FACTORY_LLM", "claude_agent")
    from factory.agents.providers.claude_agent import ClaudeAgentProvider

    assert isinstance(get_provider(), ClaudeAgentProvider)


def test_deepseek_requires_api_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        DeepSeekProvider()


def test_deepseek_parses_structured_reply_and_prices_usage():
    seen = {}

    def respond(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["Authorization"]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"approved": true, "comments": ["lgtm"]}'}}
                ],
                "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000},
            },
        )

    provider = DeepSeekProvider(
        api_key="sk-test", http_client=httpx.Client(transport=httpx.MockTransport(respond))
    )
    parsed, usage = provider.complete(
        task=None, system="you review", user="review this", response_model=ReviewResult
    )

    assert isinstance(parsed, ReviewResult) and parsed.approved
    assert seen["url"] == "https://api.deepseek.com/chat/completions"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"]["model"] == "deepseek-chat"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    # the role's JSON schema is sent with the system prompt so replies validate
    assert "approved" in seen["body"]["messages"][0]["content"]
    assert usage.input_tokens == 1_000_000 and usage.output_tokens == 1_000_000
    assert usage.usd == pytest.approx(0.27 + 1.10)


def test_deepseek_env_overrides(monkeypatch):
    monkeypatch.setenv("FACTORY_DEEPSEEK_MODEL", "deepseek-reasoner")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://proxy.example/v1/")
    provider = DeepSeekProvider(api_key="sk-test")
    assert provider._model == "deepseek-reasoner"
    assert provider._base_url == "https://proxy.example/v1"
