from contextlib import closing

import pytest

from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler
from tests.test_scheduler import Clock, action


def setup(tmp_path):
    clock = Clock()
    store = MissionStore(tmp_path / "attempt.sqlite", clock=clock)
    mid = store.create(dict(request_id="start", profile="adaptive", deliverable="process",
                            problem="Track overdue library returns", auto_recover=True,
                            max_iterations=4))["id"]
    runner = Scheduler(store, lease_seconds=30)
    action(runner, mid, "schedule")
    return runner, mid, clock


def test_reviewed_result_recovers_atomically_without_dispatch(tmp_path):
    runner, mid, clock = setup(tmp_path)
    lease = runner.claim()
    runner.stage(lease, "dispatched")
    details = dict(progress=True, next_action="Inspect one handover")
    runner.stage(lease, "reviewed", details)
    clock.now += 31
    restarted = Scheduler(MissionStore(runner.store.path, clock=clock))
    assert restarted.claim() is None
    assert restarted.store.get(mid)["iterations"] == 1
    assert restarted.store.get(mid)["status"] == "active"
    with closing(restarted.store.connect()) as db:
        assert db.execute("select count(*) from mission_attempt").fetchone()[0] == 0
        checkpoint = db.execute(
            "select response from mission_events where mission_id=? and operation='checkpoint' "
            "order by revision desc limit 1", (mid,)).fetchone()[0]
    assert details == __import__("json").loads(checkpoint)["details"]


def test_ambiguous_external_write_requires_owner_review(tmp_path):
    runner, mid, clock = setup(tmp_path)
    lease = runner.claim()
    runner.stage(lease, "dispatched")
    runner.stage(lease, "external_write")
    clock.now += 31
    restarted = Scheduler(MissionStore(runner.store.path, clock=clock))
    assert restarted.claim() is None
    assert restarted.store.get(mid)["status"] == "paused"
    assert restarted.store.get(mid)["iterations"] == 0
    with closing(restarted.store.connect()) as db:
        attempt = db.execute("select stage from mission_attempt where mid=?", (mid,)).fetchone()
    assert attempt[0] == "external_write"


def test_reviewed_attempt_cannot_change_or_skip_stages(tmp_path):
    runner, mid, _ = setup(tmp_path)
    lease = runner.claim()
    from buildstencil.mission_store import Conflict
    with pytest.raises(Conflict):
        runner.stage(lease, "reviewed", dict(next_action="skip dispatch"))
    runner.stage(lease, "dispatched")
    runner.stage(lease, "reviewed", dict(next_action="finished"))
    with pytest.raises(Conflict):
        runner.stage(lease, "reviewed", dict(next_action="changed"))
