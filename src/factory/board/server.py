"""Kanban board: a local web UI to track each agent's work per project.

Reads live state from Temporal (falls back to the on-disk project.json when the
workflow is finished or the server is down) and lets a human act on it: approve
or reject gates, toggle per-ticket approval, and send feedback — all via the
same signals the CLI uses. Stdlib HTTP server only; no extra dependencies.
"""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from factory.artifacts.store import ProjectStore, factory_root
from factory.board.page import PAGE_HTML
from factory.domain.models import ProjectState


class TemporalBridge:
    """One asyncio loop on a thread so sync HTTP handlers can query/signal Temporal."""

    def __init__(self, connect_timeout: float = 3.0):
        self._connect_timeout = connect_timeout
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()
        self._client = None

    def _call(self, coro, timeout: float = 15.0):
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout)

    async def _get_client(self):
        if self._client is None:
            from factory.orchestration.worker import connect

            self._client = await asyncio.wait_for(connect(), self._connect_timeout)
        return self._client

    def live_state(self, project_id: str) -> ProjectState | None:
        async def go():
            client = await self._get_client()
            handle = client.get_workflow_handle(project_id)
            return await handle.query("status", result_type=ProjectState)

        try:
            return self._call(go())
        except Exception:
            return None

    def signal(self, project_id: str, name: str, *args) -> None:
        async def go():
            client = await self._get_client()
            await client.get_workflow_handle(project_id).signal(name, *args)

        self._call(go())


def project_payload(project_id: str, bridge: TemporalBridge | None = None) -> dict:
    """Everything the board shows for one project, JSON-ready."""
    store = ProjectStore(project_id)
    live_state = bridge.live_state(project_id) if bridge else None
    state = live_state or store.load_state()

    agents: dict[str, dict] = {}
    for entry in store.read_ledger():
        agent = agents.setdefault(
            entry.role, {"role": entry.role, "tasks": 0, "usd": 0.0, "last_task": "", "last_ts": ""}
        )
        agent["tasks"] += 1
        agent["usd"] = round(agent["usd"] + entry.usage.usd, 6)
        agent["last_task"] = entry.task_kind
        agent["last_ts"] = entry.ts.isoformat()

    events = store.read_events()[-30:]
    return {
        "state": json.loads(state.model_dump_json()),
        "live": live_state is not None,
        "agents": sorted(agents.values(), key=lambda a: a["last_ts"], reverse=True),
        "events": [json.loads(e.model_dump_json()) for e in reversed(events)],
    }


def list_project_ids() -> list[str]:
    root = factory_root() / "projects"
    if not root.exists():
        return []
    return sorted(
        d.name for d in root.iterdir() if d.is_dir() and (d / "project.json").exists()
    )


def board_snapshot(bridge: TemporalBridge | None = None) -> dict:
    projects = []
    for project_id in list_project_ids():
        try:
            projects.append(project_payload(project_id, bridge))
        except Exception:
            continue  # partially written project dirs never break the board
    # newest project first, matching how operators actually watch the factory
    projects.reverse()
    return {"projects": projects}


class BoardHandler(BaseHTTPRequestHandler):
    bridge: TemporalBridge | None = None  # set by make_server

    # -- plumbing ------------------------------------------------------------

    def log_message(self, *args) -> None:  # keep the terminal quiet
        pass

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode(), "application/json")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw or b"{}")

    # -- routes ----------------------------------------------------------------

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE_HTML.encode(), "text/html; charset=utf-8")
        elif self.path == "/api/projects":
            self._json(200, board_snapshot(self.bridge))
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        parts = [p for p in self.path.split("/") if p]
        # /api/projects/<id>/gates/<gate-id> | ticket-approval | feedback
        if len(parts) < 4 or parts[:2] != ["api", "projects"]:
            self._json(404, {"error": "not found"})
            return
        project_id, action = parts[2], parts[3]
        try:
            body = self._body()
            if action == "gates" and len(parts) == 5:
                from factory.orchestration.workflows import GateDecision

                self.bridge.signal(
                    project_id,
                    "approve",
                    GateDecision(
                        gate_id=parts[4],
                        approved=bool(body.get("approved")),
                        note=str(body.get("note", "")),
                        by="human:board",
                    ),
                )
            elif action == "ticket-approval":
                self.bridge.signal(project_id, "set_ticket_approval", bool(body.get("enabled")))
            elif action == "feedback":
                self.bridge.signal(project_id, "customer_feedback", str(body.get("text", "")))
            else:
                self._json(404, {"error": "unknown action"})
                return
            self._json(200, {"ok": True})
        except Exception as exc:  # Temporal down, workflow finished, bad body, ...
            self._json(502, {"error": str(exc)})


def make_server(port: int, bridge: TemporalBridge | None = None) -> ThreadingHTTPServer:
    handler = type("Handler", (BoardHandler,), {"bridge": bridge or TemporalBridge()})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def serve(port: int = 8642) -> None:
    server = make_server(port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
