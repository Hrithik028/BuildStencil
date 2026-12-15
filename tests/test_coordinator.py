import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from buildstencil import coordinator
from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler
from buildstencil.releases import Releases
from buildstencil.mission_report import mission_report
from buildstencil.pilots import source
from buildstencil.projects import load_project


def test_orphaned_worktree_requires_inspection_without_deleting_files(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create({"request_id": "demo", "problem": "Compare slots", "profile": "study"})["id"]
    old = tmp_path / "products" / mid / "trees" / "orphan"
    old.mkdir(parents=True)
    (old / "note").write_text("pending")
    scheduler = Scheduler(store)
    scheduler.action(mid, {"request_id": "run", "expected_revision": 1, "action": "schedule"})
    checkpoint = scheduler.tick(coordinator.Coordinator(store))
    assert checkpoint["status"] == "waiting_for_input"
    assert checkpoint["details"]["recovery"]["worktrees"] == 1
    assert (old / "note").read_text() == "pending"
    assert scheduler.status(mid)["calls"] == 0


def test_model_child_is_bound_to_cancellation(monkeypatch):
    from buildstencil import agents
    from unittest.mock import MagicMock
    child = MagicMock()
    child.poll.return_value = None
    child.returncode = 1
    monkeypatch.setattr(agents.shutil, "which", lambda _: "stub")
    monkeypatch.setattr(agents.subprocess, "Popen", MagicMock(return_value=child))
    child.__enter__.return_value = child
    with pytest.raises(agents.AgentError):
        agents.call_codex("analyst", {}, on_cancel=lambda stop: stop())
    child.terminate.assert_called_once()


def test_product_worktrees_to_releases_and_feedback(tmp_path, monkeypatch):
    """Real Git with a verifier double. No model calls, browser or daemon needed here."""
    path = tmp_path / "missions.db"
    store = MissionStore(path)
    mid = store.create({"request_id": "start", "profile": "study", "problem": "Compare group replies"})["id"]
    runner = Scheduler(store)
    runner.action(mid, {"action": "schedule", "request_id": "schedule", "expected_revision": 1})
    monkeypatch.setattr(coordinator, "ensure_runtime", lambda: None)
    real_verify = coordinator.verify_candidate

    def probe(files, checks, journey, **kwargs):
        assert files in [source(v) for v in ("V1", "B1", "V2")]
        assert journey
        return [{"id": i, "passed": True} for i in ["startup", *(c["id"] for c in checks)]], ["rendered"]

    monkeypatch.setattr(coordinator, "verify_candidate",
                        lambda *args, **kwargs: real_verify(*args, probe=probe, **kwargs))
    first = runner.tick(coordinator.Coordinator(store))
    builds = first["details"]["builds"]
    assert builds["V1"]["base_commit"] == builds["B1"]["base_commit"]
    assert builds["V1"]["commit"] != builds["B1"]["commit"]
    assert builds["V1"]["status"] == builds["B1"]["status"] == "verified"
    before = Releases(store).get(mid, "V1")
    assert runner.tick(coordinator.Coordinator(store)) is None
    store = MissionStore(path)
    store.record(mid, "feedback", {"request_id": "decision", "expected_revision": first["revision"],
                                  "candidate": "V1", "source": "owner", "decision": "test_partial_attendance",
                                  "text": "Show partial attendance separately."})
    second = Scheduler(store).tick(coordinator.Coordinator(store))
    follow_up = second["details"]["builds"]["V2"]
    assert follow_up["base_commit"] == builds["V1"]["commit"]
    assert follow_up["status"] == "verified"
    releases = Releases(store)
    archive, audit = releases.get(mid, "V2")
    assert audit["parent_digest"] == before[1]["digest"]
    assert load_project(archive)[0] == source("V2")
    assert before == releases.get(mid, "V1")
    report = mission_report(store, mid)
    assert len(report["releases"]) == 3
    assert report["recommendation"] is None
    assert "partial attendance separately" not in json.dumps(report)


def test_real_process_restart_recovers_before_dispatch(tmp_path):
    path = tmp_path / "restart.db"
    prepare = """
from pathlib import Path
import sys
from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler
store = MissionStore(Path(sys.argv[1]))
mid = store.create({"problem":"Research a class timetable","request_id":"create"})["id"]
runner = Scheduler(store, lease_seconds=0.1)
runner.action(mid, {"action":"schedule","request_id":"start","expected_revision":1})
lease = runner.claim()
lease.reserve()
print(mid)
"""
    mid = subprocess.check_output([sys.executable, "-c", prepare, str(path)], text=True,
                                  cwd=Path(__file__).parents[1]).strip()
    runner = Scheduler(MissionStore(path))
    deadline = time.monotonic() + 3
    while not runner.recover() and time.monotonic() < deadline:
        time.sleep(.03)
    assert runner.status(mid)["status"] == "paused"
    assert runner.status(mid)["calls"] == 1
    assert runner.claim() is None


def test_public_query_never_includes_private_evidence_and_refreshes(tmp_path, monkeypatch):
    now = 1000
    store = MissionStore(tmp_path / "research.db", clock=lambda: now)
    with pytest.raises(ValueError):
        store.create({"request_id": "private", "problem": "Secret", "public_query": "Test"})
    mid = store.create({"request_id": "new", "problem": "Private workflow",
                        "research_mode": "provided_and_public", "public_query": "Scheduling"})["id"]
    queries = []
    def public(query, enabled):
        assert enabled
        queries.append(query)
        return [{"id": "reference", "kind": "public", "text": "Planning schedules"}]
    monkeypatch.setattr(coordinator, "public_search", public)
    runner = Scheduler(store)
    runner.action(mid, {"action": "schedule", "request_id": "start", "expected_revision": 1})
    handler = coordinator.Coordinator(store)
    first = runner.tick(handler)
    assert first["status"] == "active"
    assert runner.tick(handler) is None
    now += 86400
    refreshed = runner.tick(handler)
    assert not refreshed["details"]["progress"]
    assert queries == ["Scheduling", "Scheduling"]
