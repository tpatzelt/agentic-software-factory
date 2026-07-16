"""Cross-project factory memory (docs/05-self-improvement.md).

Lessons live in FACTORY_ROOT/memory/lessons.jsonl — plain, human-editable.
`relevant_lessons` is called by the agent runtime to inject guidance into prompts.
"""

from __future__ import annotations

from pathlib import Path

from factory.artifacts.store import factory_root
from factory.domain.models import Lesson

MAX_INJECTED = 5


def _path(root: Path | None = None) -> Path:
    return (root or factory_root()) / "memory" / "lessons.jsonl"


def append_lessons(lessons: list[Lesson], root: Path | None = None) -> None:
    path = _path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        for lesson in lessons:
            f.write(lesson.model_dump_json() + "\n")


def load_lessons(root: Path | None = None) -> list[Lesson]:
    path = _path(root)
    if not path.exists():
        return []
    return [
        Lesson.model_validate_json(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def relevant_lessons(role: str, root: Path | None = None) -> list[Lesson]:
    """Most recent lessons for a role, capped at MAX_INJECTED."""
    matching = [lesson for lesson in load_lessons(root) if lesson.role == role]
    return matching[-MAX_INJECTED:]
