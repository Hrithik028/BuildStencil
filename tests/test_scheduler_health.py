from contextlib import closing

from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler
from tests.test_scheduler import Clock


def test_supervisor_heartbeat_and_clean_shutdown(tmp_path):
    clock = Clock()
    runner = Scheduler(MissionStore(tmp_path / "health.sqlite", clock=clock))
    assert runner.health()["state"] == "stopped"
    runner.start(lambda lease: None, interval=0.02, workers=2)
    assert runner.health()["state"] == "healthy"
    assert runner.health()["running_instances"] == 1
    runner.close()
    assert runner.health()["state"] == "stopped"


def test_stale_supervisor_heartbeat_is_reported(tmp_path):
    clock = Clock()
    runner = Scheduler(MissionStore(tmp_path / "stale.sqlite", clock=clock))
    runner._pulse(2)
    with closing(runner.store.connect()) as db, db:
        db.execute("UPDATE scheduler_instances SET heartbeat_at=?", (clock() - 31,))
    result = runner.health()
    assert result["state"] == "degraded" and result["stale_instances"] == 1
