"""Synthetic fixtures exclusively. No actual observation or consent receipts."""
import json
from contextlib import closing

import pytest

from buildstencil.trials import sign_observation
from fieldkit.batch import ingest
from tests.test_trials import lab, freeze, lock, trial, TIMES, SECRET


def cohort(lab):
    _, mid, _ = lab
    policy = freeze(lab, source="observed")
    binding = lock(lab, policy)
    entries, permissions = [], {}
    for arm, times in TIMES.items():
        for case, seconds in zip(policy["answers"], times, strict=True):
            body = trial(lab, policy, binding, arm, case, elapsed_seconds=seconds)
            del body["request_id"], body["expected_revision"]
            participant = body["trial"]["participant_ref"]
            body["consent_ref"] = "receipt-" + participant
            permissions[body["consent_ref"]] = [mid, "test", binding["lock_digest"], participant, "evaluate"]
            body["signature"] = sign_observation(SECRET, mid, binding["lock_digest"], body)
            entries.append(body)
    return entries, permissions


@pytest.mark.parametrize("issue", ["bad_signature", "synthetic", "wrong_release", "revoked", "future", "duplicate"])
def test_invalid_tail_rolls_back_whole_batch(lab, issue):
    store, mid, _ = lab
    rows, register = cohort(lab)
    row = rows[-1]
    if issue == "duplicate":
        rows.append(rows[0])
    elif issue == "revoked":
        register[row["consent_ref"]][-1] = "withdraw"
    elif issue == "bad_signature":
        row["signature"] = "0"*64
    else:
        row["trial"].update({"synthetic": dict(source="synthetic"), "wrong_release": dict(artifact_ref="other"),
                             "future": dict(observed_at="2099-01-01T00:00:00Z")}[issue])
        row["signature"] = sign_observation(SECRET, mid, register[row["consent_ref"]][2], row)
    before = store.store.get(mid)
    with pytest.raises(ValueError):
        ingest(store, mid, "test", rows, register)
    assert store.store.get(mid) == before
    assert not store.results(mid, "test")["trial_ids"]


def test_batch_replay_withdrawal_retracts_selection(lab):
    store, mid, _ = lab
    rows, register = cohort(lab)
    result = ingest(store, mid, "test", rows, register)
    assert result["decision"] == "select" and result["active"] == 15
    assert ingest(store, mid, "test", rows, register) == (result | {"accepted": 0})
    old = rows[5]
    receipt = register[old["consent_ref"]]
    receipt[-1] = "withdraw"
    correction = dict(old, supersedes=old["trial"]["trial_id"], reason="withdrawal",
                      trial=dict(old["trial"], trial_id="withdrawal", status="withdrawn",
                                 answer=None, elapsed_seconds=None))
    correction["signature"] = sign_observation(SECRET, mid, receipt[2], correction)
    result = ingest(store, mid, "test", [correction], register)
    assert result["decision"] == "unknown" and result["active"] == 14 and result["missing"] == 1
    assert store.store.get(mid)["recommendation"] is None
    assert ingest(store, mid, "test", [correction], register)["accepted"] == 0
    assert 49 not in store.results(mid, "test")["scores"]["A"]["durations"]
    with closing(store.store.connect()) as db:
        record = json.loads(db.execute("SELECT record FROM trial_records WHERE active=0").fetchone()[0])
        assert record["trial"]["answer"] is None and record["trial"]["elapsed_seconds"] is None
        for event in db.execute("SELECT payload,response FROM mission_events WHERE operation='trial/test'"):
            body = json.loads(event["payload"])
            if body["trial"]["participant_ref"] == receipt[3]:
                assert body["trial"]["answer"] is None and body["trial"]["elapsed_seconds"] is None
            assert not json.loads(event["response"])["result"]["scores"]["A"]["durations"]
