"""Controlled study simulations. Signing keys and observations are fixtures only."""

import hashlib
from datetime import datetime, timezone

import pytest

from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.trials import TrialStore, sign_observation


SECRET = "test-only-observer-secret"
NOW = 1700000000


@pytest.fixture
def lab(tmp_path):
    missions = MissionStore(tmp_path / "lab.db", clock=lambda: NOW)
    mid = missions.create({"problem": "Schedule a rehearsal", "request_id": "start"})["id"]
    versions = {key: hashlib.sha256(key.encode()).hexdigest() for key in ["v1", "v2", "grid"]}
    store = TrialStore(missions, lambda db, mid, version: versions.get(version), {"tester": SECRET})
    return store, mid, versions


def request(store, mid, key, **fields):
    return {"request_id": key, "expected_revision": store.store.get(mid)["revision"], **fields}


def freeze(lab, exp="test", source="synthetic", methods=None):
    store, mid, _ = lab
    policy = {
        "protocol_id": exp, "source": source,
        "methods": methods or {"chat": "manual", "A": "v1", "B": "grid"}, "control": "chat",
        "answers": {"single": ["wed"], "none": ["none"], "multiple": ["thu", "mon"],
                    "duplicate": ["none"], "late": ["fri"]},
        "required_successes": 4, "minimum_gain": 1, "seconds_per_success": 60,
    }
    store.freeze(mid, request(store, mid, exp, policy=policy, control_instructions="Compare replies"))
    return policy


def lock(lab, policy):
    store, mid, _ = lab
    exp = policy["protocol_id"]
    count = len(policy["methods"]) * len(policy["answers"])
    return store.lock(mid, exp, request(store, mid, exp + "-lock",
                                        participants=[f"{exp}-P{i}" for i in range(count)]))


def trial(lab, policy, binding, method, case, **changes):
    store, mid, _ = lab
    exp = policy["protocol_id"]
    participant = next(k for k, value in binding["allocation"].items()
                       if value["method"] == method and value["case_id"] == case)
    row = {
        "trial_id": "session-" + participant, "protocol_id": exp, "method": method,
        "participant_ref": participant, "case_id": case, "source": policy["source"],
        "artifact_ref": binding["bindings"][method], "elapsed_seconds": 55,
        "answer": policy["answers"][case][-1], "assisted": False, "status": "answered",
        "violation": False, "observed_at": datetime.fromtimestamp(NOW, timezone.utc).isoformat(),
        **changes,
    }
    body = request(store, mid, row["trial_id"], trial=row)
    if row["source"] == "observed":
        body.update(observer="tester", consent_ref="anonymous-fixture")
        body["signature"] = sign_observation(SECRET, mid, binding["lock_digest"], body)
    return body


def play(lab, policy, times):
    store, mid, _ = lab
    binding = lock(lab, policy)
    for method in policy["methods"]:
        for case, elapsed in zip(policy["answers"], times[method], strict=True):
            body = trial(lab, policy, binding, method, case, elapsed_seconds=elapsed)
            result = store.record(mid, policy["protocol_id"], body)
            assert store.record(mid, policy["protocol_id"], body) == result
    return result


TIMES = {"chat": [43, 72, 61, 100, 59], "A": [49, 57, 60, 45, 88], "B": [40, 55, 70, 72, 43]}


def test_withdrawal_redacts_duration_and_allows_replacement(lab):
    store, mid, _ = lab
    policy = freeze(lab)
    binding = lock(lab, policy)
    for status in ("answered", "timeout", "crash", "interrupted"):
        with pytest.raises(ValueError, match="duration"):
            store.record(mid, "test", trial(lab, policy, binding, "A", "none",
                                            status=status, elapsed_seconds=None))
    removed = trial(lab, policy, binding, "A", "none", status="withdrawn",
                    elapsed_seconds=None, answer=None)
    removed["replacement_ref"] = "fresh"
    score = store.record(mid, "test", removed)["result"]["scores"]["A"]
    assert score["excluded"] == 1 and score["durations"] == [] and "none" in score["missing"]
    new = trial(lab, policy, binding, "A", "none", participant_ref="fresh", trial_id="new-trial")
    score = store.record(mid, "test", new)["result"]["scores"]["A"]
    assert score["replaced"] == 1 and score["durations"] == [55]


@pytest.mark.parametrize(("times", "winner", "decision"), [
    (TIMES, "A", "select"),
    (TIMES | {"B": [41, 40, 50, 57, 59]}, "B", "select"),
    (TIMES | {"B": TIMES["A"]}, None, "tie"),
    (TIMES | {"chat": TIMES["A"]}, None, "retain"),
])
def test_simulated_results_replayed_without_promotion(lab, times, winner, decision):
    store, mid, versions = lab
    result = play(lab, freeze(lab), times)
    assert result["result"]["winner"] == winner
    assert result["result"]["decision"] == decision
    assert result["recommendation"] is None and result["result"]["promotion"] is None
    reopened = TrialStore(MissionStore(store.store.path), lambda db, mid, version: versions.get(version))
    assert reopened.results(mid, "test") == result["result"]


def test_observer_provenance_and_stale_evidence(lab):
    store, mid, _ = lab
    policy = freeze(lab, source="observed")
    binding = lock(lab, policy)
    valid = trial(lab, policy, binding, "A", "single")
    for invalid in [
        valid | {"signature": "0" * 64},
        valid | {"consent_ref": ""},
        valid | {"observer": "invented"},
        valid | {"trial": valid["trial"] | {"answer": "other"}},
        trial(lab, policy, binding, "A", "single", source="synthetic"),
        trial(lab, policy, binding, "A", "single", observed_at="2099-01-01T00:00:00Z"),
        trial(lab, policy, binding, "A", "single", participant_ref="unallocated"),
    ]:
        with pytest.raises(ValueError):
            store.record(mid, "test", invalid)
    store.record(mid, "test", valid)
    with pytest.raises(ValueError):
        store.record(mid, "test", trial(lab, policy, binding, "A", "single", trial_id="duplicate"))
    store.store.record(mid, "feedback", request(store, mid, "fix", text="Scope changed", source="owner"))
    with pytest.raises(Conflict):
        store.record(mid, "test", trial(lab, policy, binding, "A", "none"))


def test_followup_can_lose_to_incumbent_and_guardrail_removes_it(lab):
    store, mid, _ = lab
    assert play(lab, freeze(lab, source="observed"), TIMES)["recommendation"] == "v1"
    methods = {"chat": "v1", "A": "v2"}
    followup = freeze(lab, "followup", "observed", methods)
    losing = play(lab, followup, {"chat": TIMES["A"], "A": TIMES["chat"]})
    assert losing["recommendation"] == "v1"
    policy = freeze(lab, "safety", "observed", methods)
    binding = lock(lab, policy)
    result = store.record(mid, "safety", trial(lab, policy, binding, "chat", "none",
                                               violation=True, answer="tue"))
    assert result["recommendation"] is None and result["result"]["suspended"] == "chat"
    with pytest.raises(Conflict):
        store.record(mid, "safety", trial(lab, policy, binding, "A", "single"))
    with pytest.raises(Conflict):
        lock(lab, freeze(lab, "unsafe", "observed"))


def test_rejects_unknown_and_changed_releases(lab):
    store, mid, versions = lab
    policy = freeze(lab)
    original = versions.pop("grid")
    with pytest.raises(Conflict):
        lock(lab, policy)
    versions["grid"] = original
    binding = lock(lab, policy)
    versions["grid"] = "a" * 64
    with pytest.raises(Conflict):
        store.record(mid, "test", trial(lab, policy, binding, "A", "single"))


def test_interruption_replacement_and_audited_correction(lab):
    store, mid, _ = lab
    policy = freeze(lab)
    binding = lock(lab, policy)
    initial = trial(lab, policy, binding, "A", "none", status="interrupted", answer=None)
    initial["replacement_ref"] = "new"
    store.record(mid, "test", initial)
    substitute = trial(lab, policy, binding, "A", "none", participant_ref="new",
                       trial_id="redo", elapsed_seconds=90)
    response = store.record(mid, "test", substitute)
    assert response["result"]["scores"]["A"]["replaced"] == 1
    correction = trial(lab, policy, binding, "A", "none", participant_ref="new",
                       trial_id="corrected", elapsed_seconds=59)
    correction.update(supersedes="redo", reason="Transcription error")
    fixed = store.record(mid, "test", correction)
    assert fixed["result"]["scores"]["A"]["successes"] == 1
    assert "redo" not in fixed["result"]["trial_ids"]
    assert store.store.timeline(mid)["events"][-2]["input"]["trial"]["trial_id"] == "redo"


def test_signed_post_decision_correction_retracts_stale_promotion(lab):
    store, mid, _ = lab
    policy = freeze(lab, source="observed")
    assert play(lab, policy, TIMES)["recommendation"] == "v1"
    events = store.store.timeline(mid)["events"]
    lock_data = next(e["response"] for e in events if e["operation"] == "lock/test")
    original = trial(lab, policy, lock_data, "A", "single")
    corrected = trial(lab, policy, lock_data, "A", "single", trial_id="new", assisted=True)
    corrected.update(supersedes=original["trial"]["trial_id"], reason="Observer omitted assistance")
    corrected["signature"] = sign_observation(SECRET, mid, lock_data["lock_digest"], corrected)
    result = store.record(mid, "test", corrected)
    assert result["recommendation"] is None
    assert result["result"]["scores"]["A"]["successes"] == 3
    assert result["result"]["decision"] == "retain"
    assert store.store.get(mid)["recommendation"] is None
