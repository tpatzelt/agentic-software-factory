"""Customer/operator CLI: submit intent, watch, steer, approve, take over."""

from __future__ import annotations

import asyncio
import secrets
import subprocess
import time

import typer
from rich.console import Console
from rich.table import Table
from temporalio.client import Client, WorkflowHandle

from factory.artifacts.store import ProjectStore
from factory.domain.models import ApprovalGate, Budget, ProjectConfig, ProjectState
from factory.orchestration.worker import TASK_QUEUE, connect, run_worker

app = typer.Typer(help="Agentic software factory", no_args_is_help=True)
console = Console()


def _run(coro):
    return asyncio.run(coro)


async def _handle(client: Client, project_id: str) -> WorkflowHandle:
    return client.get_workflow_handle(project_id)


# ---------------------------------------------------------------------------


@app.command()
def worker():
    """Run the factory's workforce (Temporal worker). Keep this running."""
    console.print(f"[bold]factory worker[/] on task queue '{TASK_QUEUE}' — ctrl-c to stop")
    _run(run_worker())


@app.command()
def submit(
    intent: str,
    budget: float = typer.Option(5.0, help="max USD for this project"),
    auto_approve: bool = typer.Option(False, help="resolve gates automatically (demo mode)"),
    require_ticket_approval: bool = typer.Option(
        False, help="every completed ticket waits for your sign-off (toggle later via board/CLI)"
    ),
    feedback_wait: int = typer.Option(120, help="seconds to wait for feedback per increment"),
):
    """Submit vague customer intent; returns the project id."""

    async def go() -> str:
        client = await connect()
        project_id = f"p-{secrets.token_hex(3)}"
        state = ProjectState(
            id=project_id,
            intent=intent,
            config=ProjectConfig(
                budget=Budget(max_usd=budget),
                auto_approve=auto_approve,
                require_ticket_approval=require_ticket_approval,
                feedback_wait_seconds=feedback_wait,
            ),
        )
        from factory.orchestration.workflows import ProjectWorkflow

        await client.start_workflow(
            ProjectWorkflow.run, state, id=project_id, task_queue=TASK_QUEUE
        )
        return project_id

    project_id = _run(go())
    console.print(f"accepted: project [bold]{project_id}[/]")
    console.print(f"  factory status {project_id}   # live state")
    console.print(f"  factory gates {project_id}    # approvals waiting on you")


@app.command()
def status(project_id: str):
    """Live project state (falls back to on-disk snapshot if Temporal is down)."""

    async def go() -> ProjectState | None:
        try:
            client = await connect()
            handle = await _handle(client, project_id)
            return await handle.query("status", result_type=ProjectState)
        except Exception:
            try:
                return ProjectStore(project_id).load_state()
            except FileNotFoundError:
                return None

    state = _run(go())
    if state is None:
        console.print(f"[red]unknown project {project_id}[/]")
        raise typer.Exit(1)

    budget = state.config.budget
    console.print(f"[bold]{state.id}[/] — {state.intent!r}")
    console.print(
        f"phase: [bold]{state.phase.value}[/]"
        + (" [yellow](paused)[/]" if state.paused else "")
        + f" · increment {state.increment}"
        + f" · budget ${budget.spent_usd:.2f} / ${budget.max_usd:.2f} ({budget.status().value})"
    )
    if state.tickets:
        table = Table(title="tickets")
        for col in ("id", "story", "title", "status", "attempts"):
            table.add_column(col)
        for t in state.tickets:
            table.add_row(t.id, t.story_id, t.title, t.status.value, str(t.attempts))
        console.print(table)
    open_gates = state.open_gates()
    if open_gates:
        console.print("[yellow]open gates (waiting on a human):[/]")
        for g in open_gates:
            console.print(f"  {g.id} ({g.kind.value}) {g.subject}")
    if state.summary:
        console.print(f"[green]{state.summary}[/]")
        console.print(f"workspace: {ProjectStore(project_id).workspace}")


@app.command()
def gates(project_id: str):
    """List open approval gates / escalations."""

    async def go():
        client = await connect()
        handle = await _handle(client, project_id)
        return await handle.query("open_gates", result_type=list[ApprovalGate])

    open_gates = _run(go())
    if not open_gates:
        console.print("no open gates")
        return
    for g in open_gates:
        console.print(f"[bold]{g.id}[/] ({g.kind.value}, {g.status.value}) {g.subject}")
    console.print(f"\nresolve with: factory approve {project_id} <gate-id> [--note ...]")


def _decide(project_id: str, gate_id: str, approved: bool, note: str):
    async def go():
        from factory.orchestration.workflows import GateDecision

        client = await connect()
        handle = await _handle(client, project_id)
        await handle.signal(
            "approve", GateDecision(gate_id=gate_id, approved=approved, note=note)
        )

    _run(go())
    console.print(f"gate {gate_id}: {'approved' if approved else 'rejected'}")


@app.command()
def approve(project_id: str, gate_id: str, note: str = typer.Option("", help="optional note")):
    """Approve an open gate (human sign-off)."""
    _decide(project_id, gate_id, True, note)


@app.command()
def reject(project_id: str, gate_id: str, note: str = typer.Option("", help="reason")):
    """Reject an open gate."""
    _decide(project_id, gate_id, False, note)


def _signal(project_id: str, name: str, *args):
    async def go():
        client = await connect()
        handle = await _handle(client, project_id)
        await handle.signal(name, *args)

    _run(go())


@app.command()
def feedback(project_id: str, text: str):
    """Send customer feedback (feeds the next increment)."""
    _signal(project_id, "customer_feedback", text)
    console.print("feedback delivered")


@app.command()
def redirect(project_id: str, text: str):
    """Inject operator guidance into upcoming agent work."""
    _signal(project_id, "redirect", text)
    console.print("guidance delivered")


@app.command("ticket-approval")
def ticket_approval(project_id: str, mode: str = typer.Argument(..., help="on | off")):
    """Toggle whether every completed ticket needs your sign-off."""
    if mode not in ("on", "off"):
        console.print("[red]mode must be 'on' or 'off'[/]")
        raise typer.Exit(1)
    _signal(project_id, "set_ticket_approval", mode == "on")
    console.print(f"ticket approval {mode}: every completed ticket "
                  + ("now waits for you" if mode == "on" else "proceeds without sign-off"))


@app.command()
def board(port: int = typer.Option(8642, help="port for the board UI")):
    """Serve the kanban board: track each agent's work, approve gates, toggle policies."""
    from factory.board.server import serve

    console.print(f"factory board on [bold]http://127.0.0.1:{port}[/] — ctrl-c to stop")
    serve(port)


@app.command()
def pause(project_id: str):
    """Pause at the next step boundary (state stays inspectable)."""
    _signal(project_id, "pause")
    console.print("pause requested")


@app.command()
def resume(project_id: str):
    """Resume a paused project."""
    _signal(project_id, "resume")
    console.print("resumed")


@app.command()
def cancel(project_id: str):
    """Cancel gracefully (retrospective still runs)."""
    _signal(project_id, "cancel_project")
    console.print("cancel requested")


@app.command()
def events(project_id: str, tail: int = typer.Option(0, help="show only the last N events")):
    """Full audit trail from events.jsonl."""
    entries = ProjectStore(project_id).read_events()
    if tail:
        entries = entries[-tail:]
    for e in entries:
        console.print(
            f"[dim]{e.ts:%H:%M:%S}[/] [bold]{e.kind:<20}[/] [{e.actor}] {e.message}"
        )


@app.command()
def ledger(project_id: str):
    """Cost ledger: effort vs. value, per role."""
    entries = ProjectStore(project_id).read_ledger()
    if not entries:
        console.print("no spend recorded")
        return
    table = Table(title=f"{project_id} cost ledger")
    for col in ("role", "task", "in tokens", "out tokens", "usd"):
        table.add_column(col)
    total = 0.0
    for e in entries:
        total += e.usage.usd
        table.add_row(
            e.role,
            e.task_kind,
            str(e.usage.input_tokens),
            str(e.usage.output_tokens),
            f"{e.usage.usd:.4f}",
        )
    console.print(table)
    console.print(f"total: ${total:.4f}")


@app.command()
def demo(intent: str = typer.Argument("I want a chatbot")):
    """End-to-end offline demo: dev server + worker + one auto-approved project."""

    async def go():
        server = None
        try:
            await connect()
        except Exception:
            console.print("starting temporal dev server (headless)...")
            server = subprocess.Popen(
                ["temporal", "server", "start-dev", "--headless"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for _ in range(60):
                try:
                    await connect()
                    break
                except Exception:
                    time.sleep(1)

        stop = asyncio.Event()
        worker_task = asyncio.create_task(run_worker(stop))
        await asyncio.sleep(1)

        client = await connect()
        project_id = f"p-{secrets.token_hex(3)}"
        state = ProjectState(
            id=project_id,
            intent=intent,
            config=ProjectConfig(
                budget=Budget(max_usd=5.0), auto_approve=True, feedback_wait_seconds=0
            ),
        )
        from factory.orchestration.workflows import ProjectWorkflow

        console.print(f"project [bold]{project_id}[/]: {intent!r} (auto-approve demo mode)")
        handle = await client.start_workflow(
            ProjectWorkflow.run, state, id=project_id, task_queue=TASK_QUEUE
        )
        final: ProjectState = await handle.result()

        stop.set()
        await worker_task
        if server:
            server.terminate()
        return final

    final = _run(go())
    console.print(f"\n[bold green]{final.phase.value.upper()}[/]: {final.summary}")
    store = ProjectStore(final.id)
    console.print(f"workspace: {store.workspace}")
    console.print(f"audit log: factory events {final.id}")
    console.print(f"costs:     factory ledger {final.id}")


if __name__ == "__main__":
    app()
