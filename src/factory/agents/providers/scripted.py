"""Deterministic provider for offline demos and tests (ADR-0002).

Returns realistic role outputs for the built-in "chatbot" scenario. The point
is honesty of the *process*: scripted developer output is real code that must
pass the real pytest/ruff/smoke gates. With FACTORY_SCRIPTED_BUGGY=1 (default)
the first developer attempt for the core ticket contains a lint bug, so the
fast feedback loop (gate fail -> feedback -> fix) is exercised end-to-end.

The scenario is intent-agnostic: any intent yields a small CLI chatbot-style
product whose brief quotes the actual intent. Swap FACTORY_LLM=anthropic for
real, intent-specific generation.
"""

from __future__ import annotations

import os

from pydantic import BaseModel

from factory.domain.models import Usage

# simulated cost per task kind: (input_tokens, output_tokens), priced at Opus rates
_USAGE = {
    "intake": (1200, 500),
    "write_stories": (1800, 900),
    "design_architecture": (2500, 1200),
    "develop_ticket": (4000, 3000),
    "review_ticket": (2500, 600),
    "qa_increment": (2200, 700),
    "retrospective": (3000, 500),
}
_IN_USD, _OUT_USD = 5 / 1_000_000, 25 / 1_000_000


def _usage(kind: str) -> Usage:
    tokens_in, tokens_out = _USAGE.get(kind, (1000, 500))
    return Usage(
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        usd=round(tokens_in * _IN_USD + tokens_out * _OUT_USD, 6),
    )


CHATBOT_PY = '''\
"""Chatterbox: a small rule-based command-line chatbot."""

import sys

GREETINGS = ("hello", "hi", "hey", "good morning", "good afternoon")
FAREWELLS = {"quit", "exit", "bye"}


def respond(message: str) -> str:
    """Return the bot's reply to a single user message."""
    text = message.strip().lower()
    if not text:
        return "Say something and I'll do my best to help."
    if text in FAREWELLS:
        return "Goodbye!"
    if any(greeting in text for greeting in GREETINGS):
        return "Hello there! How can I help you today?"
    if "help" in text:
        return "I can chat with you. Try greeting me, or type 'quit' to exit."
    if "name" in text:
        return "I'm Chatterbox, your friendly command-line chatbot."
    if "how are you" in text:
        return "I'm doing great, thanks for asking!"
    return "Interesting! Tell me more, or type 'help' to see what I can do."


def main() -> None:
    print("Chatterbox ready. Type 'quit' to exit.")
    for line in sys.stdin:
        print(f"Bot: {respond(line)}")
        if line.strip().lower() in FAREWELLS:
            return


if __name__ == "__main__":
    main()
'''

# First-attempt variant with an unused import: fails the ruff gate on purpose.
CHATBOT_PY_BUGGY = CHATBOT_PY.replace("import sys\n", "import os\nimport sys\n", 1)

TEST_CHATBOT_PY = '''\
from chatbot import respond


def test_greeting_gets_greeting():
    assert "hello there" in respond("Hi!").lower()


def test_help_describes_abilities():
    assert "chat" in respond("help").lower()


def test_farewell():
    assert respond("quit") == "Goodbye!"


def test_unknown_input_gets_fallback():
    assert "tell me more" in respond("flurbish gronk").lower()


def test_empty_input():
    assert "say something" in respond("   ").lower()
'''

TEST_CLI_PY = '''\
import io
import sys

import chatbot


def test_main_replies_and_exits(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("hello\\nquit\\n"))
    chatbot.main()
    out = capsys.readouterr().out
    assert "Chatterbox ready" in out
    assert "Bot: Hello there!" in out
    assert "Goodbye!" in out
'''

PRODUCT_README = """\
# Chatterbox

A small rule-based command-line chatbot, built by the agentic software factory.

## Run

    ./run.sh        # or: python chatbot.py

Type messages; `quit` exits.

## Test

    python -m pytest
"""

RUN_SH = "#!/bin/sh\nexec python chatbot.py\n"


class ScriptedProvider:
    def complete(self, *, task, system: str, user: str, response_model: type[BaseModel]):
        handler = getattr(self, f"_{task.kind}", None)
        if handler is None:
            raise ValueError(f"scripted provider has no handler for task kind {task.kind!r}")
        data = handler(task.payload)
        return response_model.model_validate(data), _usage(task.kind)

    # -- role handlers -------------------------------------------------------

    def _intake(self, payload: dict) -> dict:
        intent = payload.get("intent", "")
        return {
            "goal": (
                f"Deliver a small, working command-line chatbot based on the customer "
                f"intent: {intent!r}"
            ),
            "target_users": "People who want a friendly assistant in their terminal.",
            "in_scope": [
                "Rule-based replies to greetings, small talk, and a help command",
                "Interactive command-line loop with graceful exit",
                "Automated tests and a run script",
            ],
            "out_of_scope": [
                "LLM-backed answers, memory of past conversations",
                "GUI or web frontend",
                "Deployment beyond a local run script",
            ],
            "assumptions": [
                "A terminal application is an acceptable first increment",
                "English-only conversation is acceptable initially",
            ],
            "open_questions": [
                "Should the bot's persona/tone be configurable later?",
            ],
        }

    def _write_stories(self, payload: dict) -> dict:
        return {
            "stories": [
                {
                    "id": "s-1",
                    "title": "Core reply engine",
                    "narrative": (
                        "As a user I want the bot to reply sensibly to greetings, help "
                        "requests, and unknown input so that talking to it feels natural."
                    ),
                    "acceptance_criteria": [
                        "A greeting message yields a greeting reply",
                        "'help' describes what the bot can do",
                        "Unknown input yields a friendly fallback inviting more",
                        "'quit' yields a farewell message",
                    ],
                    "priority": 1,
                },
                {
                    "id": "s-2",
                    "title": "Interactive command-line loop",
                    "narrative": (
                        "As a user I want to run the chatbot in my terminal and chat "
                        "line by line so that I can actually use it."
                    ),
                    "acceptance_criteria": [
                        "Running the program starts a prompt loop announcing readiness",
                        "Each input line gets a 'Bot: ' prefixed reply",
                        "'quit' cleanly exits the program",
                    ],
                    "priority": 2,
                },
            ]
        }

    def _design_architecture(self, payload: dict) -> dict:
        return {
            "stack": ["Python 3.12+ (stdlib only)", "pytest for tests", "ruff-clean code"],
            "components": [
                "chatbot.respond: pure rule-based reply function (testable core)",
                "chatbot.main: stdin/stdout loop wrapping respond()",
            ],
            "file_layout": [
                "chatbot.py",
                "tests/test_chatbot.py",
                "tests/test_cli.py",
                "conftest.py",
                "run.sh",
                "README.md",
            ],
            "decisions": [
                {
                    "topic": "Reply engine",
                    "choice": "Deterministic rules over an LLM call",
                    "rationale": (
                        "Zero dependencies and fully testable acceptance criteria; an "
                        "LLM backend can replace respond() later without changing the loop."
                    ),
                },
                {
                    "topic": "Interface",
                    "choice": "Plain stdin/stdout CLI",
                    "rationale": "Smallest increment the customer can actually use and react to.",
                },
            ],
            "run_command": "python chatbot.py",
            "smoke_probe": "hello",
            "smoke_expect": "Hello there",
        }

    def _develop_ticket(self, payload: dict) -> dict:
        story_id = payload.get("ticket", {}).get("story_id", "s-1")
        had_failures = bool(payload.get("gate_failures"))
        buggy_mode = os.environ.get("FACTORY_SCRIPTED_BUGGY", "1") != "0"

        if story_id == "s-1":
            source = CHATBOT_PY_BUGGY if (buggy_mode and not had_failures) else CHATBOT_PY
            changes = [
                {"path": "chatbot.py", "content": source},
                {"path": "tests/test_chatbot.py", "content": TEST_CHATBOT_PY},
                {"path": "conftest.py", "content": ""},
                {"path": "README.md", "content": PRODUCT_README},
            ]
            notes = (
                "Fixed the lint failure from the previous attempt (unused import)."
                if had_failures
                else "Implemented the pure reply engine with tests."
            )
        else:
            changes = [
                {"path": "chatbot.py", "content": CHATBOT_PY},
                {"path": "tests/test_cli.py", "content": TEST_CLI_PY},
                {"path": "run.sh", "content": RUN_SH},
            ]
            notes = "Implemented the interactive loop, CLI test, and run script."
        return {"changes": changes, "notes": notes}

    def _review_ticket(self, payload: dict) -> dict:
        return {
            "approved": True,
            "comments": [
                "Changes match the architecture; respond() stays pure and testable.",
                "Tests cover the ticket's acceptance criteria.",
            ],
        }

    def _qa_increment(self, payload: dict) -> dict:
        gates_passed = bool(payload.get("gates_passed", True))
        verdicts = []
        for story in payload.get("stories", []):
            verdicts.append(
                {
                    "story_id": story["id"],
                    "accepted": gates_passed,
                    "reason": (
                        "All acceptance criteria demonstrated by passing tests and smoke run."
                        if gates_passed
                        else "Quality gates failing; criteria cannot be considered met."
                    ),
                }
            )
        return {"verdicts": verdicts}

    def _retrospective(self, payload: dict) -> dict:
        lessons = []
        existing = {lesson.get("lesson") for lesson in payload.get("existing_lessons", [])}
        if payload.get("gate_failures", 0) > 0:
            lesson = (
                "Run a mental ruff pass before emitting code: every import must be "
                "used. Unused imports were the top gate failure."
            )
            if lesson not in existing:
                lessons.append(
                    {
                        "role": "developer",
                        "context": "python-cli",
                        "lesson": lesson,
                        "evidence": f"{payload.get('gate_failures')} gate failure(s) this project",
                    }
                )
        lesson2 = (
            "Define smoke probe/expectation strings from actual planned output text, "
            "so the deploy gate never fails on wording."
        )
        if payload.get("projects_seen", 0) == 0 and lesson2 not in existing:
            lessons.append(
                {
                    "role": "architect",
                    "context": "python-cli",
                    "lesson": lesson2,
                    "evidence": "smoke gate passed on first try when phrased this way",
                }
            )
        return {"lessons": lessons}
