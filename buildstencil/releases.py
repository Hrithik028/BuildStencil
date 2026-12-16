"""Verification gates for a release. Only coordinator-owned code publishes ZIPs."""

import hashlib
import json
import re
from contextlib import closing
from copy import deepcopy

from buildstencil.browser import run_journey
from buildstencil.containers import verify_http_project
from buildstencil.mission_store import Conflict
from buildstencil.runtimes import detect_runtime
from buildstencil.projects import (checks_passed, load_project, package_project, replay_project,
                                   validate_checks, validate_files)
from buildstencil.workflow import ReplayError


def sha(data):
    return hashlib.sha256(data).hexdigest()


def combine_checks(parent, proposed):
    checks = {check["id"]: check for check in parent}
    for check in proposed:
        if check["id"] in checks and check != checks[check["id"]]:
            raise ValueError("A frozen check changed meaning")
        checks[check["id"]] = check
    return validate_checks(list(checks.values()))


def _probe(files, checks, journey, screenshot=None):
    observations = []
    results = verify_http_project(files, checks, browser=lambda container: observations.extend(
        run_journey(container, journey, screenshot=screenshot)))
    return results, observations


def replay_release(archive, evidence, *, probe=_probe):
    if sha(archive) != evidence["digest"]:
        raise ReplayError("Artifact digest changed")
    _, saved = load_project(archive)
    if saved["plan"].get("kind", "web") != evidence.get("kind", "web"):
        raise ReplayError("Release verification kind changed")
    def verify(files, checks):
        if evidence.get("runtime", "python") != detect_runtime(files):
            raise ReplayError("Release evidence runtime changed")
        if evidence.get("kind") == "api":
            if evidence["journey"] or evidence["observations"]:
                raise ReplayError("API release has unexpected browser evidence")
            return verify_http_project(files, checks)
        results, observations = probe(files, checks, evidence["journey"])
        if not observations or observations != evidence["observations"]:
            raise ReplayError("Browser evidence changed")
        return results
    return replay_project(archive, verify=verify)


def verify_candidate(files, contract, reviewer, *, parent=None, probe=_probe, screenshot=None, challenge=None):
    """Every archive must independently rebuild and reproduce its browser results."""
    validate_files([{"path": k, "contents": v} for k, v in files.items()])
    inherited, journey = [], []
    if parent:
        archive, prior = parent
        replay_release(archive, prior, probe=probe)
        _, report = load_project(archive)
        inherited = report["plan"]["checks"]
        previous = report["plan"].get("challenge")
        if previous and challenge is not None and previous != challenge:
            raise ReplayError("Parent challenge changed")
        challenge = previous or challenge
        journey = prior["journey"]
    checks = combine_checks(inherited, contract["checks"])
    if contract["journey"][:len(journey)] != journey:
        journey = journey + contract["journey"]
    else:
        journey = contract["journey"]
    api = contract.get("kind") == "api"
    if parent and api != (prior.get("kind") == "api"):
        raise ReplayError("Cannot change the parent verification kind")
    if api and journey:
        raise ReplayError("API release has unexpected browser journey")
    results, observed = ((verify_http_project(files, checks), []) if api
                         else probe(files, checks, journey, screenshot=screenshot))
    if not checks_passed(results, checks) or (not api and not observed):
        failed = [r["id"] for r in results if not r["passed"]]
        raise ReplayError(f"Verification failed: {failed or 'missing results'}")
    if challenge is not None:
        challenge = validate_checks(challenge)
        extra = verify_http_project(files, challenge)
        if not checks_passed(extra, challenge):
            raise ReplayError("Independent challenge failed")
    review = reviewer(dict(files), deepcopy(checks), deepcopy(results), deepcopy(observed))
    if (not isinstance(review, dict) or review.get("approved") is not True
            or not isinstance(review.get("explanation"), str) or not review["explanation"].strip()):
        raise ReplayError("Independent review rejected candidate")
    # Omit private brief, transcripts, source material and raw reviewer notes from the ZIP.
    report = {"kind": "project", "plan": {"checks": checks},
              "attempts": [{"checks": results, "review": {"approved": True}}]}
    if api:
        report["plan"]["kind"] = "api"
    if challenge is not None:
        report["plan"]["challenge"] = challenge
        report["attempts"][-1]["challenge"] = extra
    archive = package_project(files, report)
    evidence = {"digest": sha(archive), "runtime": detect_runtime(files),
                "journey": journey, "observations": observed,
                "review": review, "parent_digest": parent[1]["digest"] if parent else None,
                "check_count": len(checks)}
    if api:
        evidence["kind"] = "api"
    replay_release(archive, evidence, probe=probe)
    return archive, evidence


class Releases:
    def __init__(self, store):
        self.store = store
        with closing(store.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS product_releases (
                mid TEXT REFERENCES missions(id), version TEXT, archive BLOB NOT NULL,
                evidence TEXT NOT NULL, PRIMARY KEY(mid, version))""")

    @staticmethod
    def digest(db, mid, version):
        row = db.execute("SELECT * FROM product_releases WHERE mid=? AND version=?",
                         (mid, version)).fetchone()
        if row and json.loads(row["evidence"])["digest"] == sha(row["archive"]):
            return sha(row["archive"])
        return None

    def get(self, mid, version):
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT * FROM product_releases WHERE mid=? AND version=?",
                             (mid, version)).fetchone()
            if not row:
                raise LookupError("No verified release")
            evidence = json.loads(row["evidence"])
            if sha(row["archive"]) != evidence["digest"]:
                raise Conflict("Artifact digest changed")
            if (db.execute("SELECT 1 FROM sqlite_master WHERE name='trial_suspensions'").fetchone()
                    and db.execute("SELECT 1 FROM trial_suspensions WHERE mid=? AND digest=?",
                                   (mid, evidence["digest"])).fetchone()):
                raise Conflict("Release suspended because of a guardrail violation")
            return row["archive"], evidence

    def save(self, mid, version, package, *, revision, lease_token=None):
        archive, evidence = package
        if not re.fullmatch("[a-zA-Z0-9_-]{1,80}", version) or sha(archive) != evidence["digest"]:
            raise ValueError("Invalid release")
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            mission = self.store._mission(db, mid)
            now = self.store.clock()
            if (mission["status"] != "active" or now >= mission["deadline"]
                    or mission["revision"] != revision or mission["lease_token"] != lease_token
                    or (lease_token and now >= mission["lease_until"])):
                raise Conflict("Stale release or inactive mission")
            if db.execute("SELECT 1 FROM product_releases WHERE mid=? AND version=?",
                          (mid, version)).fetchone():
                raise Conflict("Release already exists")
            db.execute("INSERT INTO product_releases VALUES (?,?,?,?)",
                       (mid, version, archive, json.dumps(evidence, allow_nan=False)))
