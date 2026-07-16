import pytest


@pytest.fixture(autouse=True)
def factory_root(tmp_path, monkeypatch):
    """Isolate every test's factory state under a temp dir."""
    root = tmp_path / "factory-root"
    monkeypatch.setenv("FACTORY_ROOT", str(root))
    return root
