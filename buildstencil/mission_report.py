"""Export aggregate evidence from one consistent read-only mission snapshot.

The timeline is private. Export allow-listed fields instead of attempting to
scrub participant data, generated text or provider diagnostics after the fact.
"""

import json
import re
from contextlib import closing

from buildstencil.releases import sha


def _fingerprint(value):
    return value if isinstance(value, str) and re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", value) else None


def _comparison(result, policy, revision, bindings=None):
    # Even arm names, case IDs and protocol IDs are free-text user inputs.
    control = policy["control"]
    names = {control: "control"}
    for arm in policy["methods"]:
        if arm != control:
            names[arm] = f"alternative_{len(names)}"
    scores = {}
    for arm, score in result.get("scores", {}).items():
        scores[names[arm]] = {
            **{k: score[k] for k in ("successes", "gain", "violations", "errors", "assisted",
                                     "timeouts", "crashes", "excluded", "replaced", "outcome", "reasons")},
            "missing": len(score["missing"]),
        }
    return {
        "revision": revision, "source": policy["source"], "slots_per_method": len(policy["answers"]),
        "version_digests": {names[arm]: _fingerprint(value) for arm, value in (bindings or {}).items()},
        "minimum_successes": policy["required_successes"], "seconds": policy["seconds_per_success"],
        "decision": result.get("decision", "unknown"), "reason": result.get("reason", "no_trials"),
        "winner": names.get(result.get("winner")), "scores": scores,
        "lock_digest": _fingerprint(result.get("lock_digest")),
    }


def _release(row, mid, suspended):
    evidence = json.loads(row["evidence"])
    version = row["version"]
    valid = sha(row["archive"]) == evidence["digest"]
    status = "verified" if valid else "integrity_failure"
    if evidence["digest"] in suspended:
        status = "suspended"
    return {
        "version": version, "status": status,
        "kind": "api" if evidence.get("kind") == "api" else "web",
        "runtime": evidence.get("runtime", "python") if evidence.get("runtime","python") in ("python","node","flask","sqlite") else None,
        "url": f"/missions/{mid}/releases/{version}/artifact" if status == "verified" else None,
        "checks": evidence.get("check_count"), "browser_observations": len(evidence.get("observations", [])),
        "approved": evidence.get("review", {}).get("approved") is True,
        **{key: _fingerprint(evidence.get(key)) for key in (
            "digest", "commit", "source_digest", "parent_digest", "plan_digest", "evidence_digest")},
    }


def _research(details):
    report = details["research"]
    evidence = report.get("evidence", [])
    builds = details.get("builds", {})
    attempts = 0
    for item in builds.values():
        while item:
            attempts += len(item.get("history", []))
            item = item.get("previous_attempt")
    return {
        "decision": report["decision"], "digest": _fingerprint(report.get("digest")),
        "references": [_fingerprint(item["digest"]) for item in evidence if item["status"] == "available"],
        "failed_sources": sum(item["status"] == "failed" for item in evidence),
        "expired_sources": sum(item["status"] == "expired" for item in evidence),
        "contradictions": sum(item.get("stance") == "contradicts" for item in report.get("claims", [])),
        "deferred": sum(h["status"] == "deferred" for h in report.get("hypotheses", [])),
        "open_questions": len(report.get("gaps", [])),
        "failed_builds": sum(item["status"] == "failed" for item in builds.values()),
        "task_attempts": attempts,
        "route": details.get("strategy",{}).get("route"),
        "runtime": details.get("strategy",{}).get("runtime"),
        "benchmark_digest": _fingerprint(details.get("evaluation",{}).get("benchmark_digest")),
        "challenge_digest": _fingerprint(details.get("challenge_digest")),
        "withheld": details.get("evaluation",{}).get("withheld"),
    }


def _next(status, releases, comparisons, research, feedback_pending):
    if status in ("completed", "stopped"):
        return "Review the final evidence and any unresolved limitations."
    if status == "paused":
        return "Inspect the private checkpoint before resuming."
    if any(r["status"] != "verified" for r in releases):
        return "Investigate withdrawn or changed builds before any new exposure."
    if feedback_pending:
        return "Review new feedback and confirm whether the current comparison still applies."
    if research and research["decision"] == "discovery":
        return "Read the private plan at /discovery and test its assumptions before starting a new mission."
    if research and research.get("route") == "process":
        return "Review the proposed procedure at /deliverable and record its measured outcome."
    if research and research.get("route") in ("investigation","unsupported"):
        return "Review the investigation and unresolved questions before authorizing a build."
    if research and research["decision"] != "build":
        return "Resolve the research gap before commissioning a prototype."
    if research and research["failed_builds"]:
        return "Review failed verification and repair the affected candidate."
    if comparisons:
        latest = comparisons[-1]
        if latest["decision"] == "blocked":
            return "Investigate the failed guardrail or missing verification before proceeding."
        if latest["source"] == "observed":
            if latest["decision"] == "unknown":
                return "Complete the missing trial slots under the locked protocol."
            return "Review slow or failed cases and compare the result on fresh examples."
    if releases:
        return "Review verified previews and freeze an authorized trial against the current method."
    return "Review the problem and supply evidence for the next comparison."


def mission_report(store, mid):
    """Return JSON-safe handoff data, including partial runs and older M1 databases."""
    releases, comparisons, research, schedule = [], [], None, None
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        mission = store._mission(db, mid)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        brief = json.loads(mission["brief"])
        if "mission_schedule" in tables:
            schedule = db.execute("SELECT * FROM mission_schedule WHERE mid=?", (mid,)).fetchone()
        suspended = set()
        if "trial_suspensions" in tables:
            suspended = {r[0] for r in db.execute("SELECT digest FROM trial_suspensions WHERE mid=?", (mid,))}
        if "product_releases" in tables:
            releases = [_release(row, mid, suspended) for row in db.execute(
                "SELECT * FROM product_releases WHERE mid=? ORDER BY rowid", (mid,))]
        if "trial_experiments" in tables:
            for row in db.execute("SELECT * FROM trial_experiments WHERE mid=?", (mid,)):
                comparisons.append(_comparison(json.loads(row["decision"] or "{}"),
                                               json.loads(row["policy"]), row["revision"],
                                               json.loads(row["bindings"] or "{}")))
        last_feedback, last_review = 0, 0
        for event in db.execute(
                """SELECT operation, revision, payload, response FROM mission_events
                   WHERE mission_id=? AND operation IN ('feedback','checkpoint','advance')
                   ORDER BY revision""", (mid,)):
            if event["operation"] == "feedback":
                last_feedback = event["revision"]
                continue
            response = json.loads(event["response"])
            if event["operation"] == "advance":
                policy = json.loads(event["payload"])["snapshot"]["policy"]
                comparisons.append(_comparison(response["result"], policy, event["revision"]))
            elif response.get("details", {}).get("research"):
                research = _research(response["details"])
                last_review = event["revision"]
    comparisons.sort(key=lambda c: c["revision"])
    limits = brief["limits"]
    status = mission["status"]
    if status != "completed" and (store.clock() >= mission["deadline"]
                                  or mission["iterations"] >= limits["max_iterations"]):
        status = "stopped"
    recommendation = mission["recommendation"]
    if not any(r["version"] == recommendation and r["status"] == "verified" for r in releases):
        recommendation = None
    calls = schedule["calls"] if schedule else 0
    return {
        "id": mid, "revision": mission["revision"], "status": status,
        "recommendation": recommendation, "research": research, "releases": releases,
        "feedback_pending": last_feedback > last_review,
        "comparisons": comparisons,
        "costs": {"calls": calls, "remaining_calls": limits["max_agent_calls"] - calls,
                  "downloads_reserved": schedule["downloads"] if schedule else 0,
                  "disk_bytes_reserved": schedule["disk_bytes"] if schedule else 0,
                  "iterations": mission["iterations"], "monetary_cost": None},
        "next_action": _next(status, releases, comparisons, research, last_feedback > last_review),
        "setup": ["Fetch a verified ZIP from its URL with bearer authentication and check its SHA-256.",
                  "Prepare the listed runtime with python -m buildstencil.containers --prepare <runtime> and run python -m buildstencil.replay release.zip.",
                  "Extract the ZIP and run docker build -t stencil-preview . in the extracted folder.",
                  "Run docker run --rm -p 127.0.0.1:8080:8000 stencil-preview and open http://127.0.0.1:8080/."],
        "examples": {
            "study": "Enter mon,tue and tue,wed on separate lines. Both people can attend tue.",
            "cook": "Scale 2 from four to six servings. The expected new quantity is 3.",
        }.get(brief.get("profile")),
        "limitations": ["Synthetic comparisons cannot establish real user benefit.",
                        "HTTP replay does not recheck browser behavior. Trial results apply only to the sample.",
                        "Private source text, user notes, raw responses and participant records are excluded."],
    }
