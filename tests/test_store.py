import pytest

from factory.artifacts.store import ProjectStore
from factory.domain.models import FactoryEvent, FileChange, ProjectState


def test_store_roundtrip():
    store = ProjectStore("p-t1")
    store.ensure()
    state = ProjectState(id="p-t1", intent="a thing")
    store.save_state(state)
    assert store.load_state().intent == "a thing"

    store.append_event(
        FactoryEvent(project_id="p-t1", kind="x", actor="test", message="hello")
    )
    events = store.read_events()
    assert len(events) == 1 and events[0].message == "hello"


def test_apply_changes_commits_to_git():
    store = ProjectStore("p-t2")
    store.ensure()
    store.apply_changes([FileChange(path="src/app.py", content="print('hi')\n")])
    store.commit("first")
    assert (store.workspace / "src" / "app.py").read_text() == "print('hi')\n"
    # second commit with no changes must not fail
    store.commit("empty")


def test_path_escape_rejected():
    store = ProjectStore("p-t3")
    store.ensure()
    with pytest.raises(ValueError):
        store.apply_changes([FileChange(path="../../evil.py", content="x")])
