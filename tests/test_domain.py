from factory.domain.models import (
    ApprovalGate,
    Budget,
    BudgetStatus,
    GateKind,
    GateReport,
    GateResult,
    GateStatus,
    ProjectConfig,
    ProjectState,
    Usage,
)


def test_budget_thresholds():
    budget = Budget(max_usd=1.0, warn_ratio=0.8)
    assert budget.status() == BudgetStatus.OK
    budget.add(Usage(usd=0.85))
    assert budget.status() == BudgetStatus.WARN
    budget.add(Usage(usd=0.20))
    assert budget.status() == BudgetStatus.EXCEEDED


def test_gate_report_failure_summary():
    report = GateReport(
        results=[
            GateResult(name="pytest", passed=True, output="ok"),
            GateResult(name="ruff", passed=False, output="F401 unused import"),
        ]
    )
    assert not report.passed
    assert "ruff" in report.failure_summary()
    assert "F401" in report.failure_summary()


def test_project_state_gate_helpers():
    state = ProjectState(id="p-1", intent="x")
    state.gates.append(ApprovalGate(id="g-1", kind=GateKind.ARCHITECTURE, subject="?"))
    state.gates.append(
        ApprovalGate(
            id="g-2", kind=GateKind.BUDGET, subject="?", status=GateStatus.APPROVED
        )
    )
    assert [g.id for g in state.open_gates()] == ["g-1"]
    assert state.gate("g-2").status == GateStatus.APPROVED
    assert state.gate("nope") is None


def test_ticket_approval_policy_knob():
    assert ProjectConfig().require_ticket_approval is False  # opt-in per project
    config = ProjectConfig(require_ticket_approval=True)
    assert config.require_ticket_approval is True
    assert GateKind.TICKET_APPROVAL.value == "ticket_approval"
