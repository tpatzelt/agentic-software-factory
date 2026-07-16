"""End-to-end: the full chatbot project against a real Temporal dev server.

Covers docs/00-vision.md success criteria 1 and parts of 2/4/5: vague intent in,
verified working software out, with events, ledger, and factory memory written.
"""

import asyncio
import shutil
import socket
import subprocess
import sys
import time

import pytest

from factory.artifacts.store import ProjectStore
from factory.domain.models import (
    Budget,
    GateKind,
    GateStatus,
    ProjectConfig,
    ProjectPhase,
    ProjectState,
    TicketStatus,
)
from factory.memory.lessons import load_lessons

pytestmark = [pytest.mark.e2e]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def temporal_server():
    if shutil.which("temporal") is None:
        pytest.skip("temporal CLI not installed")
    port = free_port()
    proc = subprocess.Popen(
        [
            "temporal",
            "server",
            "start-dev",
            "--headless",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    address = f"127.0.0.1:{port}"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        with socket.socket() as sock:
            sock.settimeout(0.5)
            try:
                sock.connect(("127.0.0.1", port))
                break
            except OSError:
                time.sleep(0.5)
    else:
        proc.terminate()
        pytest.fail("temporal dev server did not start")
    yield address
    proc.terminate()
    proc.wait(timeout=10)


async def _run_project(
    address: str, monkeypatch, project_id: str = "p-e2e", **config_kwargs
) -> ProjectState:
    monkeypatch.setenv("TEMPORAL_ADDRESS", address)
    monkeypatch.setenv("FACTORY_LLM", "scripted")
    monkeypatch.setenv("FACTORY_SCRIPTED_BUGGY", "1")

    from factory.orchestration.worker import TASK_QUEUE, connect, run_worker
    from factory.orchestration.workflows import ProjectWorkflow

    stop = asyncio.Event()
    worker_task = asyncio.create_task(run_worker(stop))
    client = await connect()

    state = ProjectState(
        id=project_id,
        intent="I want a chatbot",
        config=ProjectConfig(
            budget=Budget(max_usd=5.0),
            auto_approve=True,
            feedback_wait_seconds=0,
            **config_kwargs,
        ),
    )
    handle = await client.start_workflow(
        ProjectWorkflow.run, state, id=state.id, task_queue=TASK_QUEUE
    )
    final = await asyncio.wait_for(handle.result(), timeout=300)
    stop.set()
    await worker_task
    return final


def test_chatbot_project_end_to_end(temporal_server, monkeypatch):
    final = asyncio.run(_run_project(temporal_server, monkeypatch))

    # outcome: project finished and delivered every ticket
    assert final.phase == ProjectPhase.DONE
    assert final.tickets and all(t.status.value == "done" for t in final.tickets)
    assert final.brief and final.architecture and len(final.stories) == 2

    # economics: spend recorded and inside budget
    assert 0 < final.config.budget.spent_usd < final.config.budget.max_usd
    store = ProjectStore("p-e2e")
    assert len(store.read_ledger()) >= 6

    # deployed artifact: working software in the workspace, verified independently
    ws = store.workspace
    assert (ws / "chatbot.py").exists() and (ws / "run.sh").exists()
    check = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"], cwd=ws, capture_output=True, text=True
    )
    assert check.returncode == 0, check.stdout + check.stderr
    smoke = subprocess.run(
        [sys.executable, "chatbot.py"],
        cwd=ws,
        input="hello\nquit\n",
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert "Hello there" in smoke.stdout

    # transparency: audit log captured the loops, including the planted gate failure
    kinds = [e.kind for e in store.read_events()]
    assert "phase_changed" in kinds and "gate_opened" in kinds and "deployed" in kinds
    assert any(
        "gates failed" in e.message for e in store.read_events() if e.kind == "ticket_progress"
    ), "the buggy first attempt should have failed a gate and been fed back"

    # self-improvement: retrospective wrote lessons to factory memory
    assert any(lesson.role == "developer" for lesson in load_lessons())

    # git history: one commit per accepted attempt
    log = subprocess.run(
        ["git", "log", "--oneline"], cwd=ws, capture_output=True, text=True
    ).stdout
    assert "t-1" in log and "t-2" in log


def test_ticket_approval_opens_a_gate_per_ticket(temporal_server, monkeypatch):
    final = asyncio.run(
        _run_project(
            temporal_server, monkeypatch, project_id="p-e2e-appr", require_ticket_approval=True
        )
    )

    assert final.phase == ProjectPhase.DONE
    assert all(t.status == TicketStatus.DONE for t in final.tickets)
    approval_gates = [g for g in final.gates if g.kind == GateKind.TICKET_APPROVAL]
    assert len(approval_gates) == len(final.tickets) == 2
    assert all(g.status == GateStatus.APPROVED for g in approval_gates)
