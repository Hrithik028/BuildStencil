import pytest

from buildstencil.coordinator import Coordinator
from buildstencil.mission_store import MissionStore
from buildstencil.recovery import exclusive, reconcile
from buildstencil.scheduler import Scheduler
from buildstencil.worktrees import Workspace, WorkspaceError
from tests.test_scheduler import Clock, action


def mission(tmp_path):
    clock = Clock()
    store = MissionStore(tmp_path / "runner.db", clock=clock)
    mid = store.create(dict(request_id="create", profile="adaptive", deliverable="process",
                            problem="Track overdue library returns", auto_recover=True))["id"]
    scheduler = Scheduler(store)
    action(scheduler, mid, "schedule")
    return scheduler, mid, clock


def test_resume_after_crash_with_modified_sibling(tmp_path):
    runner, mid, clock = mission(tmp_path)
    runner.claim().reserve(1)
    root = tmp_path / "products" / mid
    ws = Workspace(root, {"app.py": "pass"})
    clean = ws.checkout("clean", ws.base)
    dirty = ws.checkout("dirty", ws.base)
    (dirty.path / "app.py").write_text("keep me")
    runner.close()
    clock.hours(1)
    restarted = Scheduler(runner.store)
    result = restarted.tick(Coordinator(runner.store))
    assert result["details"]["recovery"] == dict(cleaned=[clean.path.name], preserved=[dirty.path.name])
    assert not clean.path.exists()
    assert (dirty.path / "app.py").read_text() == "keep me"
    assert restarted.status(mid)["calls"] == 1
    restarted.close()


def test_active_owner_and_retry_limit(tmp_path):
    runner, mid, clock = mission(tmp_path)
    assert runner.claim()
    clock.hours(1)
    with exclusive(runner.store, mid):
        assert not runner.claim()
    assert runner.store.get(mid)["status"] == "paused"
    action(runner, mid, "resume")
    for _ in range(3):
        assert runner.claim()
        clock.hours(1)
    assert not runner.claim()
    assert runner.store.get(mid)["status"] == "paused"


def test_unknown_tree_stops_recovery(tmp_path):
    ws = Workspace(tmp_path)
    (ws.trees / "foreign").mkdir()
    with pytest.raises(WorkspaceError):
        reconcile(tmp_path, lambda: None)
