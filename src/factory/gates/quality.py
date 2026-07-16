"""Structural quality gates (ADR-0004).

Gates run real tools as subprocesses inside a project workspace and return
GateResult data. Branching on the results is the workflow's job; agents only
ever see gate output as feedback.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from factory.domain.models import GateReport, GateResult

GATE_TIMEOUT_S = 60
SMOKE_TIMEOUT_S = 20
MAX_OUTPUT = 6000  # keep feedback digestible for agents


def _run(name: str, cmd: list[str], cwd: Path, stdin_text: str | None = None) -> GateResult:
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=GATE_TIMEOUT_S if stdin_text is None else SMOKE_TIMEOUT_S,
        )
        output = (proc.stdout + "\n" + proc.stderr).strip()
        passed = proc.returncode == 0
    except subprocess.TimeoutExpired as exc:
        output = f"timed out after {exc.timeout}s"
        passed = False
    duration = time.monotonic() - start
    return GateResult(name=name, passed=passed, output=output[-MAX_OUTPUT:], duration_s=duration)


def run_pytest(workspace: Path) -> GateResult:
    result = _run(
        "pytest", [sys.executable, "-m", "pytest", "-q", "--color=no", "-p", "no:cacheprovider"],
        workspace,
    )
    # "no tests collected" exits 5 — an empty test suite must not pass the gate
    if result.passed and "no tests ran" in result.output:
        return result.model_copy(update={"passed": False, "output": "no tests collected"})
    return result


def run_ruff(workspace: Path) -> GateResult:
    return _run(
        "ruff", [sys.executable, "-m", "ruff", "check", "--no-cache", "."], workspace
    )


def run_smoke(workspace: Path, run_command: str, probe: str, expect: str) -> GateResult:
    """Start the product, send the probe on stdin, expect a substring in its output."""
    result = _run("smoke", run_command.split(), workspace, stdin_text=probe + "\nquit\n")
    if result.passed and expect.lower() not in result.output.lower():
        return result.model_copy(
            update={
                "passed": False,
                "output": f"expected {expect!r} in output; got:\n{result.output}",
            }
        )
    return result


def run_code_gates(workspace: Path) -> GateReport:
    """Fast-loop gates for a ticket: tests + lint."""
    return GateReport(results=[run_pytest(workspace), run_ruff(workspace)])


def run_deploy_gates(workspace: Path, run_command: str, probe: str, expect: str) -> GateReport:
    """Deploy-time gates: everything, plus a smoke run of the entry point."""
    return GateReport(
        results=[
            run_pytest(workspace),
            run_ruff(workspace),
            run_smoke(workspace, run_command, probe, expect),
        ]
    )
