"""Kanban board: project payloads from disk and the HTTP surface (offline)."""

import json
import socket
import threading
import urllib.error
import urllib.request

from factory.artifacts.store import ProjectStore
from factory.board.server import board_snapshot, make_server, project_payload
from factory.domain.models import (
    CostLedgerEntry,
    FactoryEvent,
    ProjectState,
    Ticket,
    TicketStatus,
    Usage,
)


class OfflineBridge:
    """Board bridge stub: Temporal is unreachable, board falls back to disk."""

    def live_state(self, project_id):
        return None

    def signal(self, project_id, name, *args):
        raise ConnectionError("temporal is down")


def seed_project(project_id: str = "p-board") -> ProjectState:
    store = ProjectStore(project_id)
    store.ensure()
    state = ProjectState(id=project_id, intent="I want a chatbot")
    state.tickets = [
        Ticket(id="t-1", story_id="s-1", title="core", instructions="x", status=TicketStatus.DONE),
        Ticket(id="t-2", story_id="s-2", title="cli", instructions="x"),
    ]
    store.save_state(state)
    store.append_event(
        FactoryEvent(project_id=project_id, kind="phase_changed", actor="workflow", message="go")
    )
    store.append_ledger(
        CostLedgerEntry(
            project_id=project_id,
            role="developer",
            task_kind="develop_ticket",
            usage=Usage(input_tokens=10, output_tokens=5, usd=0.5),
        )
    )
    return state


def test_project_payload_from_disk():
    seed_project()
    payload = project_payload("p-board", bridge=OfflineBridge())
    assert payload["live"] is False
    assert payload["state"]["id"] == "p-board"
    statuses = {t["id"]: t["status"] for t in payload["state"]["tickets"]}
    assert statuses == {"t-1": "done", "t-2": "todo"}
    assert payload["agents"] == [
        {"role": "developer", "tasks": 1, "usd": 0.5,
         "last_task": "develop_ticket", "last_ts": payload["agents"][0]["last_ts"]}
    ]
    assert payload["events"][0]["kind"] == "phase_changed"


def test_board_snapshot_skips_partial_dirs(factory_root):
    seed_project()
    (factory_root / "projects" / "p-broken").mkdir(parents=True)
    (factory_root / "projects" / "p-broken" / "project.json").write_text("{not json")
    snapshot = board_snapshot(bridge=OfflineBridge())
    assert [p["state"]["id"] for p in snapshot["projects"]] == ["p-board"]


def test_http_surface_get_and_failed_signal():
    seed_project()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = make_server(port, bridge=OfflineBridge())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        html = urllib.request.urlopen(f"{base}/").read().decode()
        assert "Factory Board" in html

        data = json.loads(urllib.request.urlopen(f"{base}/api/projects").read())
        assert data["projects"][0]["state"]["id"] == "p-board"

        # signals surface Temporal errors instead of pretending they worked
        req = urllib.request.Request(
            f"{base}/api/projects/p-board/ticket-approval",
            data=json.dumps({"enabled": True}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req)
            raise AssertionError("expected HTTP 502")
        except urllib.error.HTTPError as err:
            assert err.code == 502
            assert "temporal is down" in json.loads(err.read())["error"]
    finally:
        server.shutdown()
        server.server_close()
