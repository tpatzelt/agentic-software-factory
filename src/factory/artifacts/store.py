"""On-disk project store: files are the source of truth (ADR-0003).

Layout per project (under FACTORY_ROOT, default ./.factory):

    projects/<id>/
        project.json        control-state snapshot
        events.jsonl        append-only audit log
        ledger.jsonl        cost ledger
        artifacts/          brief, stories, architecture, tickets, reports
        workspace/          git repo of the product being built
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from factory.domain.models import (
    CostLedgerEntry,
    FactoryEvent,
    FileChange,
    ProjectState,
)


def factory_root() -> Path:
    return Path(os.environ.get("FACTORY_ROOT", ".factory")).resolve()


class ProjectStore:
    def __init__(self, project_id: str, root: Path | None = None):
        self.project_id = project_id
        self.base = (root or factory_root()) / "projects" / project_id
        self.workspace = self.base / "workspace"
        self.artifacts = self.base / "artifacts"
        self.reports = self.artifacts / "reports"
        self.tickets_dir = self.artifacts / "tickets"

    # -- lifecycle ---------------------------------------------------------

    def ensure(self) -> None:
        for d in (self.workspace, self.reports, self.tickets_dir):
            d.mkdir(parents=True, exist_ok=True)
        if not (self.workspace / ".git").exists():
            self._git("init", "-q")
            self._git("config", "user.email", "factory@localhost")
            self._git("config", "user.name", "Agentic Factory")

    # -- control state -----------------------------------------------------

    def save_state(self, state: ProjectState) -> None:
        (self.base / "project.json").write_text(state.model_dump_json(indent=2))

    def load_state(self) -> ProjectState:
        return ProjectState.model_validate_json((self.base / "project.json").read_text())

    # -- audit log & ledger --------------------------------------------------

    def append_event(self, event: FactoryEvent) -> None:
        with (self.base / "events.jsonl").open("a") as f:
            f.write(event.model_dump_json() + "\n")

    def read_events(self) -> list[FactoryEvent]:
        path = self.base / "events.jsonl"
        if not path.exists():
            return []
        return [
            FactoryEvent.model_validate_json(line)
            for line in path.read_text().splitlines()
            if line.strip()
        ]

    def append_ledger(self, entry: CostLedgerEntry) -> None:
        with (self.base / "ledger.jsonl").open("a") as f:
            f.write(entry.model_dump_json() + "\n")

    def read_ledger(self) -> list[CostLedgerEntry]:
        path = self.base / "ledger.jsonl"
        if not path.exists():
            return []
        return [
            CostLedgerEntry.model_validate_json(line)
            for line in path.read_text().splitlines()
            if line.strip()
        ]

    # -- artifacts -----------------------------------------------------------

    def write_artifact(self, relative_path: str, content: str) -> Path:
        path = self._safe_join(self.artifacts, relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    # -- workspace (the product) ----------------------------------------------

    def apply_changes(self, changes: list[FileChange]) -> list[str]:
        """Write full-file changes into the workspace. Returns written paths."""
        written = []
        for change in changes:
            path = self._safe_join(self.workspace, change.path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(change.content)
            if path.suffix == ".sh":
                path.chmod(path.stat().st_mode | 0o755)
            written.append(change.path)
        return written

    def commit(self, message: str) -> None:
        self._git("add", "-A")
        # commit only if there is something staged
        diff = subprocess.run(
            ["git", "diff", "--cached", "--quiet"], cwd=self.workspace, check=False
        )
        if diff.returncode != 0:
            self._git("commit", "-q", "-m", message)

    # -- helpers ---------------------------------------------------------------

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.workspace, check=True, capture_output=True)

    @staticmethod
    def _safe_join(root: Path, relative: str) -> Path:
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError(f"path escapes project directory: {relative}")
        return path
