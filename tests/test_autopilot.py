import json
from pathlib import Path

import pytest

from buildstencil.autopilot import Autopilot
from buildstencil.releases import Releases
from buildstencil.mission_store import Conflict
from tests.test_scheduler import Clock


BODY = dict(profile="adaptive", deliverable="process", auto_recover=True,
            problem="Plan library shift handovers", max_iterations=4)


def test_restart_feedback_and_deadline(tmp_path):
    clock = Clock()
    first = Autopilot(tmp_path, BODY, clock=clock)
    assert first.step(publish_only=True)["revision"] == 2
    result = first.step()
    first.runner.close()
    assert (tmp_path / "deliverable.json").exists()
    with pytest.raises(Conflict):
        Autopilot(tmp_path, dict(BODY, problem="different"), clock=clock)
    again = Autopilot(tmp_path, BODY, clock=clock)
    assert again.step() == result
    again.store.record(again.mid, "feedback", dict(request_id="note", expected_revision=result["revision"],
                      text="A handover skipped the closing checklist", source="synthetic"))
    updated = again.step()
    assert updated["revision"] > result["revision"] and updated["costs"]["calls"] == 0
    clock.hours(200)
    assert again.step()["status"] == "stopped"
    again.runner.close()


def test_export_prevents_synthetic_promotion(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("No observed winner")
    monkeypatch.setattr("buildstencil.canary.run", forbidden)
    worker = Autopilot(tmp_path, BODY, rehearse=True)
    release = Path("artifacts/adaptive/136f88168051/A-2.zip")
    archive = release.read_bytes()
    proof = json.loads(release.with_suffix(".json").read_text())
    Releases(worker.store).save(worker.mid, "sample", (archive, proof), revision=2)
    status = worker.publish()
    path = tmp_path / status["exports"][0]["archive"]
    assert path.read_bytes() == archive
    path.write_bytes(b"damaged")
    assert worker.publish() == status
    assert path.read_bytes() == archive
    worker.runner.close()
