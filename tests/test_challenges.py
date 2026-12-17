from contextlib import closing

import pytest

from buildstencil import challenges
from buildstencil.mission_store import MissionStore, Conflict
from buildstencil.missions import intake
from buildstencil.scheduler import Scheduler
from tests.test_studio import BODY, check


def setup_mission(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create(dict(BODY, auto_challenge=True))["id"]
    runner = Scheduler(store)
    runner.action(mid, dict(request_id="go", action="schedule", expected_revision=1))
    return store, runner.claim()


def writer():
    return dict(in_scope=True, explanation="Fresh cases",
                checks=[check("three", "/third", 3), check("four", "/fourth", 4)])


def test_audit_and_immutable_reuse(tmp_path):
    store, lease = setup_mission(tmp_path)
    seen = []
    def agent(role, context):
        seen.append(role)
        assert "files" not in context
        if role == "challenge_writer":
            return writer()
        assert "existing" not in context and "explanation" not in context
        return dict(approved=True, explanation="Independently checked")
    args = store, lease, lease.brief["contract"]
    saved = challenges.prepare(*args, agent)
    assert saved["checks"] == writer()["checks"]
    assert challenges.prepare(*args, agent) == saved
    assert seen == ["challenge_writer", "challenge_auditor"]
    with pytest.raises(ValueError, match="differs"):
        challenges.prepare(store, lease, {}, agent)
    with closing(store.connect()) as db, db:
        db.execute("UPDATE automatic_challenges SET data='{}'")
    with pytest.raises(ValueError, match="changed"):
        challenges.load(store, lease.mid)


def test_failed_audit_and_stale_lease_cannot_publish(tmp_path):
    store, lease = setup_mission(tmp_path)
    args = store, lease, lease.brief["contract"]
    def agent(role, context):
        return writer() if role == "challenge_writer" else dict(approved=False, explanation="Ambiguous")
    assert challenges.prepare(*args, agent) is None
    assert challenges.load(store, lease.mid) is None
    lease._cancel()
    with pytest.raises(Conflict):
        challenges.prepare(*args, lambda role, _: writer() if role == "challenge_writer"
                           else dict(approved=True, explanation="ok"))
    assert challenges.load(store, lease.mid) is None


def test_rejects_repeated_inputs_and_mixed_modes(tmp_path):
    store, lease = setup_mission(tmp_path)
    spec = lease.brief["contract"]
    with pytest.raises(ValueError, match="repeated"):
        challenges.prepare(store, lease, spec, lambda *_: dict(writer(), checks=spec["checks"]))
    for options in [dict(auto_challenge=1), dict(auto_challenge=True, challenge=spec["checks"])]:
        with pytest.raises(ValueError):
            intake(dict(BODY, **options))
