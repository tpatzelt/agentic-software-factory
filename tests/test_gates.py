from factory.gates.quality import run_code_gates, run_smoke

GOOD = '''\
def add(a, b):
    return a + b
'''

GOOD_TEST = '''\
from app import add


def test_add():
    assert add(1, 2) == 3
'''

BAD = '''\
import os


def add(a, b):
    return a - b
'''


def make_workspace(tmp_path, source, test):
    (tmp_path / "app.py").write_text(source)
    (tmp_path / "conftest.py").write_text("")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_app.py").write_text(test)
    return tmp_path


def test_gates_pass_on_good_code(tmp_path):
    ws = make_workspace(tmp_path, GOOD, GOOD_TEST)
    report = run_code_gates(ws)
    assert report.passed, report.failure_summary()


def test_gates_fail_on_bad_code(tmp_path):
    ws = make_workspace(tmp_path, BAD, GOOD_TEST)
    report = run_code_gates(ws)
    assert not report.passed
    summary = report.failure_summary()
    assert "pytest" in summary  # wrong arithmetic -> failing test
    assert "ruff" in summary  # unused import -> lint failure


def test_empty_test_suite_fails_gate(tmp_path):
    (tmp_path / "app.py").write_text(GOOD)
    (tmp_path / "conftest.py").write_text("")
    report = run_code_gates(tmp_path)
    assert not report.passed


def test_smoke_gate(tmp_path):
    (tmp_path / "echo.py").write_text(
        'import sys\nfor line in sys.stdin:\n    print(f"got {line.strip()}")\n'
        '    if line.strip() == "quit":\n        break\n'
    )
    ok = run_smoke(tmp_path, "python echo.py", "ping", "got ping")
    assert ok.passed, ok.output
    bad = run_smoke(tmp_path, "python echo.py", "ping", "definitely missing")
    assert not bad.passed
