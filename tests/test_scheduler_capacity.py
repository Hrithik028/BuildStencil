from concurrent.futures import ThreadPoolExecutor

import pytest

from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.scheduler import Scheduler
from tests.test_scheduler import Clock, action


def test_shared_database_enforces_global_capacity_across_supervisors(tmp_path):
    clock = Clock()
    store = MissionStore(tmp_path / "many.sqlite", clock=clock)
    runners = [Scheduler(MissionStore(store.path, clock=clock)) for _ in range(4)]
    mids = []
    for number in range(4):
        mid = store.create(dict(request_id=f"create-{number}", profile="adaptive",
                                deliverable="process", problem=f"Mission {number}"))["id"]
        action(runners[0], mid, "schedule")
        mids.append(mid)
    assert runners[0].capacity() == 2
    with ThreadPoolExecutor(max_workers=4) as pool:
        leases = list(pool.map(lambda runner: runner.claim(), runners))
    accepted = [lease for lease in leases if lease]
    assert len(accepted) == 2
    assert len({lease.mid for lease in accepted}) == 2
    with pytest.raises(Conflict, match="active leases"):
        runners[0].set_capacity(1)
    runners[0].set_capacity(3)
    extra = runners[2].claim()
    assert extra and extra.mid not in {lease.mid for lease in accepted}
    with pytest.raises(Conflict, match="active leases"):
        runners[0].set_capacity(2)
    for runner in runners:
        runner.close()


def test_shared_capacity_released_on_finish_and_configuration_is_validated(tmp_path):
    clock = Clock()
    store = MissionStore(tmp_path / "release.sqlite", clock=clock)
    runner = Scheduler(store)
    assert runner.capacity() == 2
    with pytest.raises(ValueError):
        runner.set_capacity(0)
    mids = []
    for number in range(3):
        mid = store.create(dict(request_id=str(number), profile="adaptive", deliverable="process",
                                problem=f"Mission {number}"))["id"]
        action(runner, mid, "schedule")
        mids.append(mid)
    first, second = runner.claim(), runner.claim()
    assert first and second and runner.claim() is None
    runner.finish(first, dict(progress=True, next_action="ready"))
    runner.finish(second, dict(progress=True, next_action="ready"))
    third = runner.claim()
    assert third and third.mid not in {first.mid, second.mid}


def test_eight_missions_receive_two_global_slots_without_starvation(tmp_path):
    clock = Clock()
    store = MissionStore(tmp_path / "fair.sqlite", clock=clock)
    left, right = Scheduler(store), Scheduler(MissionStore(store.path, clock=clock))
    mids = []
    for number in range(8):
        mid = store.create(dict(request_id=f"fair-{number}", profile="adaptive", deliverable="process",
                                problem=f"Fair mission {number}"))["id"]
        action(left, mid, "schedule")
        mids.append(mid)
    seen = set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(4):
            leases = list(pool.map(lambda runner: runner.claim(), (left, right)))
            assert all(leases)
            assert len({lease.mid for lease in leases}) == 2
            for lease in leases:
                seen.add(lease.mid)
                lease.scheduler.finish(lease, dict(progress=True, next_action="complete this round"))
            clock.hours(24)
    assert seen == set(mids)
