from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.scheduler import Scheduler


class Clock:
    now = 1700000000

    def __call__(self):
        return self.now

    def hours(self, count):
        self.now += count * 3600


@pytest.fixture
def schedule(tmp_path):
    clock = Clock()
    store = MissionStore(tmp_path / "jobs.sqlite", clock=clock)
    mid = store.create({"problem": "Coordinate study", "request_id": "create",
                        "max_agent_calls": 8})["id"]
    runner = Scheduler(store, lease_seconds=180)
    action(runner, mid, "schedule", review_reserve=2, max_downloads=1, max_disk_bytes=200)
    return runner, mid, clock


def action(runner, mid, kind, **kwargs):
    revision = runner.store.get(mid)["revision"]
    body = {"expected_revision": revision, "request_id": f"{kind}-{revision}",
            "action": kind, "reason": "test", **kwargs}
    result = runner.action(mid, body)
    assert runner.action(mid, body) == result
    return result


def test_seven_days_coalescing_waiting_for_feedback_and_deadline(schedule):
    runner, mid, clock = schedule
    calls = []

    def work(lease):
        calls.append(lease.token)
        lease.reserve(1)
        return {"progress": True, "waiting": len(calls) == 2, "next_action": "Ask for one trial"}

    runner.tick(work)
    clock.hours(12)
    assert runner.tick(work) is None
    clock.hours(60)
    runner = Scheduler(MissionStore(runner.store.path, clock=clock))
    assert runner.tick(work)["status"] == "waiting_for_input"
    assert runner.status(mid)["next_at"] is None
    clock.hours(48)
    assert runner.tick(work) is None
    note = {"expected_revision": runner.store.get(mid)["revision"], "request_id": "one",
            "source": "owner", "text": "Trial ready"}
    runner.store.record(mid, "feedback", note)
    runner.tick(work)
    runner.store.record(mid, "feedback", note)
    assert runner.tick(work) is None
    assert runner.status(mid)["calls"] == len(calls) == 3
    action(runner, mid, "pause")
    clock.hours(48)
    assert runner.tick(work) is None
    assert runner.status(mid)["status"] == "stopped"
    with pytest.raises(Conflict):
        action(runner, mid, "resume")
    assert len(calls) == 3


def test_expired_worker_pauses_instead_of_repeating_effects(schedule):
    runner, mid, clock = schedule
    lease = runner.claim()
    lease.reserve(2)
    clock.hours(1)
    restarted = Scheduler(MissionStore(runner.store.path, clock=clock))
    assert restarted.claim() is None
    assert restarted.status(mid)["status"] == "paused"
    assert restarted.status(mid)["calls"] == 2
    with pytest.raises(Conflict):
        runner.finish(lease, {"next_action": "stale result"})
    action(restarted, mid, "resume")
    fresh = restarted.claim()
    assert fresh.token != lease.token
    with pytest.raises(Conflict):
        lease.reserve()
    restarted.finish(fresh, {"progress": True, "next_action": "new result"})
    assert restarted.store.get(mid)["iterations"] == 1


def test_reservations_atomic_and_review_capacity_preserved(schedule):
    runner, mid, _ = schedule
    lease = runner.claim()
    assert runner.claim() is None

    def reserve(_):
        try:
            lease.reserve(2)
            return True
        except Conflict:
            return False

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(reserve, range(8))) == 3
    assert runner.status(mid)["remaining_calls"] == 2
    lease.reserve(0, downloads=1, disk_bytes=200)
    for args in ({"downloads": 1}, {"disk_bytes": 1}):
        with pytest.raises(Conflict):
            lease.reserve(0, **args)
    lease.reserve(2, review=True)
    assert runner.finish(lease, {"next_action": "done"})["status"] == "stopped"


def test_cancel_revokes_active_work_and_signals_pending_process(schedule):
    runner, mid, _ = schedule
    started, stopped = Event(), Event()

    def handler(lease):
        lease.on_cancel(stopped.set)
        started.set()
        assert stopped.wait(3)
        return {"next_action": "discard me"}

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(runner.tick, handler)
        assert started.wait(3)
        action(runner, mid, "cancel")
        assert task.result(timeout=3) is None
    assert stopped.is_set()
    assert runner.store.get(mid)["iterations"] == 0
    assert runner.status(mid)["status"] == "stopped"


def test_two_stagnant_iterations_pause(schedule):
    runner, mid, clock = schedule
    runner.tick(lambda lease: {"progress": False, "next_action": "try once more"})
    clock.hours(24)
    assert runner.tick(lambda lease: {"next_action": "retry"})["status"] == "paused"
    assert "evidence" in runner.status(mid)["next_action"]


def test_live_background_worker_and_clean_shutdown(schedule):
    runner, mid, _ = schedule
    started = Event()

    def handler(lease):
        lease.reserve()
        started.set()
        return {"progress": True, "next_action": "done", "completed": True}

    runner.start(handler, interval=0.05)
    assert started.wait(2)
    runner.close()
    assert not runner._worker.is_alive()
    assert runner.status(mid)["calls"] == 1
