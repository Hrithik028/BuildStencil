import json
import sqlite3

import pytest

from buildstencil.mission_report import mission_report
from buildstencil.mission_store import MissionStore
from buildstencil.releases import Releases, sha
from buildstencil.research import investigate
from buildstencil.scheduler import Scheduler
from buildstencil.trials import TrialStore
from docs.examples.mission import snapshot


def test_private_m1_report_does_not_export_raw_inputs(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create({"problem": "PRIVATE problem", "request_id": "create"})["id"]
    store.record(mid, "feedback", {"request_id": "feedback", "expected_revision": 1,
                                   "source": "owner", "text": "PRIVATE feedback"})
    store.record(mid, "advance", {"request_id": "run", "expected_revision": 2,
                                  "snapshot": snapshot("base")})
    report = mission_report(store, mid)
    assert "PRIVATE" not in json.dumps(report)
    assert "participant" not in report["comparisons"][0]
    assert report["comparisons"][0]["winner"] == "alternative_1"
    assert report["recommendation"] is None
    assert report["releases"] == []
    with pytest.raises(LookupError):
        mission_report(store, "unknown")


def test_scheduler_evidence_and_costs_without_untrusted_notes(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create({"problem": "PRIVATE", "profile": "study", "request_id": "create"})["id"]
    scheduler = Scheduler(store)
    scheduler.action(mid, {"request_id": "go", "action": "schedule", "expected_revision": 1})
    lease = scheduler.claim()
    lease.reserve(calls=2, downloads=1)
    findings = investigate("PRIVATE", [{"id": "PRIVATE", "text": "PRIVATE passage"}])
    scheduler.finish(lease, {"research": findings, "waiting": True, "next_action": "PRIVATE action",
                             "builds": {"A": {"status": "failed", "error": "PRIVATE failure"}}})
    report = mission_report(store, mid)
    assert "PRIVATE" not in json.dumps(report)
    assert report["costs"]["calls"] == 2 and report["costs"]["downloads_reserved"] == 1
    assert report["research"]["failed_builds"] == 1
    assert "repair" in report["next_action"]


def test_release_and_locked_trial_are_aggregated_and_tampered_zip_is_withheld(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create({"problem": "PRIVATE", "request_id": "i"})["id"]
    releases = Releases(store)
    releases.save(mid, "V1", (b"test", {"digest": sha(b"test"), "check_count": 3,
                                     "review": {"approved": True, "explanation": "PRIVATE"},
                                     "observations": ["PRIVATE data"]}), revision=1)
    trials = TrialStore(store, releases.digest)
    policy = {"protocol_id": "trial", "source": "synthetic", "required_successes": 1,
              "seconds_per_success": 60, "answers": {"PRIVATE case": ["PRIVATE answer"]},
              "methods": {"control": "manual", "PRIVATE arm": "V1"}, "control": "control"}
    trials.freeze(mid, {"policy": policy, "expected_revision": 1, "request_id": "p",
                        "control_instructions": "PRIVATE instructions"})
    binding = trials.lock(mid, "trial", {"expected_revision": 2, "request_id": "l",
                                          "participants": ["PRIVATE one", "PRIVATE two"]})
    participant, assignment = next(iter(binding["allocation"].items()))
    trials.record(mid, "trial", {"request_id": "t", "expected_revision": 3, "trial": {
        **assignment, "protocol_id": "trial", "source": "synthetic", "trial_id": "PRIVATE-trial",
        "participant_ref": participant, "answer": "PRIVATE answer", "assisted": False,
        "elapsed_seconds": 45, "violation": False, "status": "answered", "observed_at": None,
        "artifact_ref": binding["bindings"][assignment["method"]],
    }})
    report = mission_report(store, mid)
    assert "PRIVATE" not in json.dumps(report)
    assert report["comparisons"][0]["decision"] == "unknown"
    assert report["comparisons"][0]["version_digests"]["alternative_1"] == sha(b"test")
    assert report["releases"][0]["url"].endswith("V1/artifact")
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE product_releases SET archive=?", (b"changed",))
    report = mission_report(store, mid)
    assert report["releases"][0]["status"] == "integrity_failure"
    assert report["releases"][0]["url"] is None
