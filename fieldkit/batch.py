"""Atomic intake of independently signed field observations into a locked comparison."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path

from buildstencil.mission_store import MissionStore
from buildstencil.outcomes import Policy
from buildstencil.releases import Releases
from buildstencil.trials import TrialStore, _digest


def _redact(db, mid, exp, participant):
    # Remove superseded personal measurements and historical timing vectors.
    for row in db.execute("""SELECT revision, payload, response FROM mission_events
                             WHERE mission_id=? AND operation=?""", (mid, "trial/" + exp)).fetchall():
        body, response = json.loads(row["payload"]), json.loads(row["response"])
        trial = body["trial"]
        if trial["participant_ref"] == participant and trial["status"] != "withdrawn":
            trial.update(answer=None, elapsed_seconds=None)
            body.pop("signature", None)
            body["redacted"] = True
            db.execute("""UPDATE trial_records SET record=? WHERE mid=? AND exp=?
                          AND revision=? AND active=0""", (json.dumps(body), mid, exp, row["revision"]))
        for score in response["result"]["scores"].values():
            score["durations"] = []
        response["timings_redacted"] = True
        db.execute("""UPDATE mission_events SET payload=?,response=? WHERE mission_id=? AND revision=?""",
                   (json.dumps(body), json.dumps(response), mid, row["revision"]))


def ingest(store, mid, exp, entries, permissions):
    """Use a trusted consent register supplied separately from the untrusted batch."""
    if not isinstance(entries, list) or not 1 <= len(entries) <= 1000 or not isinstance(permissions, dict):
        raise ValueError("Expected a batch of 1 to 1000 entries and a separate consent register")
    with closing(store.store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = store._load(db, mid, exp, store.store._mission(db, mid))
        policy = Policy(**json.loads(row["policy"]))
        if not row["lock_digest"] or policy.source != "observed":
            raise ValueError("Requires a locked observed comparison")
        if store._versions(db, row, policy) != json.loads(row["bindings"]):
            raise ValueError("Release changed")
        seen = set()
        accepted = 0
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("trial"), dict):
                raise ValueError("Malformed observation")
            trial = entry["trial"]
            withdrawal = trial.get("status") == "withdrawn"
            fields = {"trial", "observer", "signature", "consent_ref"}
            if withdrawal:
                fields.update(("supersedes", "reason"))
            if set(entry) != fields or trial.get("source") != "observed":
                raise ValueError("Expected signed observations or withdrawal corrections")
            participant = trial.get("participant_ref")
            ref = entry["consent_ref"]
            if not isinstance(ref, str) or not isinstance(participant, str) or participant in seen:
                raise ValueError("Invalid or duplicate participant")
            seen.add(participant)
            scope = "withdraw" if withdrawal else "evaluate"
            if permissions.get(ref) != [mid, exp, row["lock_digest"], participant, scope]:
                raise ValueError("Missing, revoked or out-of-scope consent")
            if withdrawal and (entry["reason"] != "withdrawal" or trial.get("elapsed_seconds") is not None
                               or trial.get("answer") is not None):
                raise ValueError("Withdrawals must omit measurements")
            token = "batch-" + _digest(entry)
            if db.execute("""SELECT 1 FROM mission_events WHERE mission_id=? AND operation=?
                             AND request_id=?""", (mid, "trial/" + exp, token)).fetchone():
                continue
            if db.execute("""SELECT 1 FROM trial_records WHERE mid=? AND exp=? AND active=1
                             AND json_extract(record,'$.trial.participant_ref')=?
                             AND json_extract(record,'$.trial.status')='withdrawn'""",
                          (mid, exp, participant)).fetchone():
                raise ValueError("Participant already withdrawn")
            revision = store.store._mission(db, mid)["revision"]
            store._record(db, mid, exp, dict(entry, request_id=token, expected_revision=revision))
            if withdrawal:
                _redact(db, mid, exp, participant)
            accepted += 1
        current = store._load(db, mid, exp)
        result = store._score(db, current, policy)
        return dict(accepted=accepted, decision=result["decision"], reason=result["reason"],
                    active=len(result["trial_ids"]) - sum(s["excluded"] for s in result["scores"].values()),
                    missing=sum(len(s["missing"]) for s in result["scores"].values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("mission")
    parser.add_argument("experiment")
    parser.add_argument("batch", type=Path)
    parser.add_argument("permissions", type=Path)
    args = parser.parse_args()
    key = os.environ.get("BUILDSTENCIL_OBSERVER_KEY", "")
    if len(key) < 32 or not args.database.is_file():
        parser.error("Provide an existing database and configured observer key")
    store = TrialStore(MissionStore(args.database), Releases.digest, {"local": key})
    try:
        print(json.dumps(ingest(store, args.mission, args.experiment,
                                json.loads(args.batch.read_text(encoding="utf-8-sig")),
                                json.loads(args.permissions.read_text(encoding="utf-8-sig")))))
    except (ValueError, LookupError, TypeError, OSError):
        parser.error("Batch rejected. Review privately before resubmission.")
