"""Frozen comparisons, scoped artifact bindings and a replayable trial ledger.

Observed trials require an independent configured observer secret. Sign the exact
trial and consent receipt via sign_observation after locking the allocation.
Synthetic sessions have a separate source and can never change a recommendation.
"""

import hashlib
import hmac
import json
import re
from contextlib import closing
from dataclasses import asdict, replace
from datetime import datetime
from random import SystemRandom

from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.missions import text_field
from buildstencil.outcomes import Policy, Trial, compare, validate_policy


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def sign_observation(secret, mid, lock_digest, body):
    """Bind evidence and corrections to the exact allocation, versions and mission."""
    fields = {k: body.get(k) for k in ("observer", "consent_ref", "trial", "supersedes", "reason",
                                      "replacement_ref")}
    key = secret.encode() if isinstance(secret, str) else secret
    return hmac.new(key, _canonical([mid, lock_digest, fields]).encode(), "sha256").hexdigest()


class TrialStore:
    def __init__(self, missions: MissionStore, release_digest, observers=None):
        self.store = missions
        self.release_digest = release_digest
        self.observers = dict(observers or {})
        with closing(missions.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS trial_experiments (
                    mid TEXT REFERENCES missions(id), exp TEXT, policy TEXT NOT NULL,
                    instructions TEXT NOT NULL, frozen_digest TEXT NOT NULL,
                    incumbent TEXT, revision INTEGER NOT NULL, locked_at REAL,
                    bindings TEXT, allocation TEXT, lock_digest TEXT, suspended TEXT,
                    decision TEXT, PRIMARY KEY (mid, exp)
                );
                CREATE TABLE IF NOT EXISTS trial_records (
                    mid TEXT, exp TEXT, trial_id TEXT, revision INTEGER, record TEXT,
                    active INTEGER DEFAULT 1, PRIMARY KEY (mid,exp,trial_id),
                    FOREIGN KEY (mid, exp) REFERENCES trial_experiments(mid,exp)
                );
                CREATE TABLE IF NOT EXISTS trial_suspensions (
                    mid TEXT REFERENCES missions(id), digest TEXT, reason TEXT,
                    PRIMARY KEY(mid,digest)
                );
            """)

    def _change(self, mid, operation, body, change):
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self._apply(db, mid, operation, body, change)

    def _apply(self, db, mid, operation, body, change):
        """Validate and append one change inside the caller's write transaction."""
        prior = self.store._retry(db, mid, operation, body)
        if prior:
            return prior
        mission = self.store._mission(db, mid)
        if type(body.get("expected_revision")) is not int:
            raise ValueError("Supply an integer expected_revision")
        if mission["revision"] != body["expected_revision"]:
            raise Conflict("Mission revision changed")
        now = self.store.clock()
        if mission["status"] not in ("active", "waiting_for_input") or now >= mission["deadline"]:
            raise Conflict("Inactive or expired mission")
        if mission["lease_token"] and (mission["lease_until"] or 0) > now:
            raise Conflict("Mission worker is active")
        rev = mission["revision"] + 1
        data = change(db, mission, rev, now)
        if self.store.clock() >= mission["deadline"]:
            raise Conflict("Mission expired")
        response = {"id": mid, "revision": rev, **data}
        db.execute("UPDATE missions SET revision=? WHERE id=?", (rev, mid))
        self.store._append(db, operation, body, response, now)
        return response

    @staticmethod
    def _load(db, mid, exp, mission=None):
        row = db.execute("SELECT * FROM trial_experiments WHERE mid=? AND exp=?", (mid, exp)).fetchone()
        if not row:
            raise LookupError("Unknown experiment")
        if mission is not None:
            expected = row["incumbent"]
            prior = json.loads(row["decision"] or "{}")
            if prior.get("promotion"):
                expected = json.loads(row["policy"])["methods"][prior["promotion"]]
            if expected != mission["recommendation"]:
                raise Conflict("Incumbent changed. Freeze a new comparison")
            if db.execute("""SELECT 1 FROM mission_events WHERE mission_id=? AND revision>?
                            AND (operation IN ('feedback','advance','research','withdraw')
                               OR (operation='action' AND json_extract(payload,'$.action')='withdraw'))""",
                          (mid, row["revision"])).fetchone():
                raise Conflict("New evidence requires reviewing this protocol")
        return row

    def freeze(self, mid, body):
        def save(db, mission, rev, now):
            try:
                policy = Policy(**body.get("policy"))
            except TypeError as error:
                raise ValueError("Invalid trial policy") from error
            validate_policy(policy)
            exp = policy.protocol_id
            if not re.fullmatch("[a-zA-Z0-9_-]{1,100}", exp):
                raise ValueError("Invalid experiment ID")
            limits = json.loads(mission["brief"])["limits"]
            if len(policy.methods) - 1 > limits["max_candidates_per_experiment"]:
                raise Conflict("Candidate budget exceeded")
            if len(policy.methods) * len(policy.answers) > 1000:
                raise ValueError("A local comparison supports at most 1000 slots")
            instructions = text_field(body.get("control_instructions"), "control instructions")
            if len(set(policy.methods.values())) != len(policy.methods):
                raise ValueError("Use distinct versions")
            if policy.source == "observed":
                if not self.observers:
                    raise Conflict("No authorized observer configured")
                if mission["recommendation"] and policy.methods[policy.control] != mission["recommendation"]:
                    raise Conflict("Use the incumbent as the control")
            if db.execute("SELECT 1 FROM trial_experiments WHERE mid=? AND exp=?", (mid, exp)).fetchone():
                raise Conflict("Experiment already frozen")
            definition = asdict(policy)
            digest = _digest([definition, instructions])
            db.execute("""INSERT INTO trial_experiments
                          (mid,exp,policy,instructions,frozen_digest,incumbent,revision)
                          VALUES (?,?,?,?,?,?,?)""",
                       (mid, exp, _canonical(definition), instructions, digest, mission["recommendation"], rev))
            return {"experiment": exp, "source": policy.source, "frozen_digest": digest}

        return self._change(mid, "freeze", body, save)

    def _versions(self, db, row, policy):
        versions = {}
        for method, version in policy.methods.items():
            if method == policy.control and row["incumbent"] is None:
                digest = _digest([version, row["instructions"]])
            else:
                digest = self.release_digest(db, row["mid"], version)
            if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
                raise Conflict("Trial requires a verified release for each build")
            if db.execute("SELECT 1 FROM trial_suspensions WHERE mid=? AND digest=?",
                          (row["mid"], digest)).fetchone():
                raise Conflict("A release was withdrawn")
            versions[method] = digest
        if len(set(versions.values())) != len(versions):
            raise Conflict("Two versions refer to the same artifact")
        return versions

    def lock(self, mid, exp, body):
        def save(db, mission, rev, now):
            row = self._load(db, mid, exp, mission)
            if row["locked_at"] is not None:
                raise Conflict("Allocation already locked")
            policy = Policy(**json.loads(row["policy"]))
            bindings = self._versions(db, row, policy)
            people = body.get("participants")
            count = len(policy.methods) * len(policy.answers)
            if not isinstance(people, list) or len(people) != count:
                raise ValueError(f"Allocate {count} pseudonymous participants")
            for participant in people:
                text_field(participant, "participant", 128)
            if len(set(people)) != count:
                raise ValueError("Each slot needs a different participant")
            pool = people.copy()
            SystemRandom().shuffle(pool)
            allocation = {pool.pop(): {"method": m, "case_id": c}
                          for c in policy.answers for m in policy.methods}
            digest = _digest([mid, row["frozen_digest"], bindings, allocation])
            db.execute("""UPDATE trial_experiments SET locked_at=?, bindings=?, allocation=?,
                          lock_digest=?, revision=? WHERE mid=? AND exp=?""",
                       (now, _canonical(bindings), _canonical(allocation), digest, rev, mid, exp))
            return {"experiment": exp, "lock_digest": digest, "allocation": allocation,
                    "bindings": bindings, "locked_at": now, "source": policy.source}

        return self._change(mid, f"lock/{exp}", body, save)

    def _authenticate(self, mid, row, body, trial, now):
        if trial.source == "synthetic":
            if any(key in body for key in ("signature", "consent_ref", "observer")):
                raise ValueError("Do not mix simulated and observed evidence")
            return
        observer = text_field(body.get("observer"), "observer", 128)
        text_field(body.get("consent_ref"), "consent reference", 256)
        signature = text_field(body.get("signature"), "signature", 64)
        secret = self.observers.get(observer)
        if (not secret or not re.fullmatch("[0-9a-f]{64}", signature) or not hmac.compare_digest(
                sign_observation(secret, mid, row["lock_digest"], body), signature)):
            raise ValueError("Observer signature did not match")
        stamp = datetime.fromisoformat(text_field(trial.observed_at, "timestamp", 64))
        if stamp.tzinfo is None or not row["locked_at"] <= stamp.timestamp() <= now:
            raise ValueError("Observation must be timed within this exposure")

    @staticmethod
    def _score(db, row, policy):
        records = db.execute("""SELECT record FROM trial_records
                                WHERE mid=? AND exp=? AND active=1 ORDER BY revision""",
                             (row["mid"], row["exp"]))
        trials = [Trial(**json.loads(r["record"])["trial"]) for r in records]
        locked = replace(policy, methods=json.loads(row["bindings"]))
        score = compare(locked, trials, verified=locked.methods)
        result = json.loads(_canonical(asdict(score)))
        result.update(trial_ids=[t.trial_id for t in trials], lock_digest=row["lock_digest"],
                      suspended=row["suspended"], experiment=row["exp"])
        if row["suspended"]:
            result.update(promotion=None, winner=None, reason="guardrail", decision="blocked",
                          next_action="Investigate the guardrail violation before another exposure")
        elif score.decision == "unknown":
            result["next_action"] = "Collect the missing slots under the locked protocol"
        elif score.decision == "select":
            result["next_action"] = "Investigate slow cases and recheck the hypothesis with fresh inputs"
        else:
            result["next_action"] = "Review failed cases and design a discriminating experiment"
        return result

    def record(self, mid, exp, body):
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self._record(db, mid, exp, body)

    def _record(self, db, mid, exp, body):
        def save(db, mission, rev, now):
            row = self._load(db, mid, exp, mission)
            if row["locked_at"] is None or row["suspended"]:
                raise Conflict("Experiment is not open for exposure")
            if row["decision"] and json.loads(row["decision"])["decision"] != "unknown" and "supersedes" not in body:
                raise Conflict("Completed comparisons accept only explicit corrections")
            policy = Policy(**json.loads(row["policy"]))
            bindings = json.loads(row["bindings"])
            if self._versions(db, row, policy) != bindings:
                raise Conflict("Artifact has changed since lock")
            try:
                trial = Trial(**body.get("trial"))
            except TypeError as error:
                raise ValueError("Invalid trial fields") from error
            if trial.source != policy.source or trial.protocol_id != exp:
                raise ValueError("Wrong protocol or evidence source")
            if type(trial.violation) is not bool or (trial.answer is not None and not isinstance(trial.answer, str)):
                raise ValueError("Invalid guardrail or answer")
            self._authenticate(mid, row, body, trial, now)
            allocation = json.loads(row["allocation"])
            participant = text_field(trial.participant_ref, "participant", 128)
            if allocation.get(participant) != {"case_id": trial.case_id, "method": trial.method}:
                raise ValueError("Trial outside assigned slot")
            if bindings[trial.method] != trial.artifact_ref:
                raise Conflict("Wrong artifact for this method")
            key = text_field(trial.trial_id, "trial ID", 128)
            if db.execute("SELECT 1 FROM trial_records WHERE mid=? AND exp=? AND trial_id=?",
                          (mid, exp, key)).fetchone():
                raise Conflict("Duplicate trial ID")
            if "supersedes" in body:
                text_field(body.get("reason"), "correction reason")
                old = text_field(body["supersedes"], "superseded trial")
                previous = db.execute("""SELECT record FROM trial_records
                                         WHERE mid=? AND exp=? AND trial_id=? AND active=1""",
                                      (mid, exp, old)).fetchone()
                if not previous or json.loads(previous["record"])["trial"]["participant_ref"] != participant:
                    raise Conflict("A correction must replace the same participant's current record")
                if json.loads(previous["record"]).get("replacement_ref"):
                    raise Conflict("Reopen a protocol to revise an already replaced slot")
                db.execute("UPDATE trial_records SET active=0 WHERE mid=? AND exp=? AND trial_id=?",
                           (mid, exp, old))
            if "replacement_ref" in body:
                new = text_field(body["replacement_ref"], "replacement", 128)
                if trial.status not in ("withdrawn", "interrupted") or new in allocation:
                    raise ValueError("Replace an excluded participant with a fresh participant")
                allocation[new] = allocation[participant]
                db.execute("UPDATE trial_experiments SET allocation=? WHERE mid=? AND exp=?",
                           (_canonical(allocation), mid, exp))
            db.execute("""INSERT INTO trial_records(mid,exp,trial_id,revision,record)
                          VALUES (?,?,?,?,?)""", (mid, exp, key, rev, _canonical(body)))
            # Corrections recompute from the pre-experiment baseline, never from
            # the potentially invalid recommendation of the previous snapshot.
            recommendation = row["incumbent"]
            if trial.violation:
                db.execute("UPDATE trial_experiments SET suspended=? WHERE mid=? AND exp=?",
                           (trial.method, mid, exp))
                if policy.source == "observed":
                    db.execute("INSERT INTO trial_suspensions VALUES (?,?,?)", (mid, trial.artifact_ref, key))
                    if recommendation == policy.methods[trial.method]:
                        recommendation = None
                row = self._load(db, mid, exp)
            result = self._score(db, row, policy)
            if result["promotion"]:
                recommendation = policy.methods[result["promotion"]]
            if policy.source == "observed":
                db.execute("UPDATE missions SET recommendation=? WHERE id=?", (recommendation, mid))
            db.execute("UPDATE trial_experiments SET decision=?, revision=? WHERE mid=? AND exp=?",
                       (_canonical(result), rev, mid, exp))
            return {"experiment": exp, "result": result, "recommendation": recommendation}

        return self._apply(db, mid, f"trial/{exp}", body, save)

    def results(self, mid, exp):
        with closing(self.store.connect()) as db:
            db.execute("BEGIN")
            row = self._load(db, mid, exp)
            if row["locked_at"] is None:
                raise Conflict("Experiment is not locked")
            return self._score(db, row, Policy(**json.loads(row["policy"])))
