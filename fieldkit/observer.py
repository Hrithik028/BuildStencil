"""Observer-only approval of a supervised scheduling trial. Offline unless --submit."""

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from http.client import HTTPConnection, HTTPException
import json
import math
import os
from pathlib import Path
import re

from buildstencil.outcomes import Policy
from buildstencil.trials import sign_observation
from fieldkit.fieldkit import INSTRUCTIONS, LABEL, METHODS, TYPES, key


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _unique(pairs):
    result = dict(pairs)
    _check(len(result) == len(pairs), "Duplicate JSON keys")
    return result


def _read(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    _check(isinstance(data, dict), "Expected a JSON object")
    return data


def _digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def _identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value)


def tasks_digest(manifest):
    """Pin the actual cases as well as the answers in the experiment creation event."""
    _check(manifest.get("control_instructions") == INSTRUCTIONS, "Control instructions changed")
    rows, answers = manifest.get("cases"), manifest.get("answers")
    _check(isinstance(rows, dict) and isinstance(answers, dict)
           and rows.keys() == answers.keys() == set(TYPES), "Expected the five scheduling tasks")
    for name, people, options in zip(TYPES, (4, 3, 4, 3, 8), (1, 0, 2, 0, 1), strict=True):
        group = rows[name]
        _check(isinstance(group, list) and len(group) == people and all(
            isinstance(row, list) and row and all(isinstance(s, str) and LABEL.fullmatch(s) for s in row)
            for row in group
        ), "Invalid scheduling task")
        computed = key(group)
        _check(answers[name] == computed and (computed == ["none"] if not options else len(computed) == options),
               "Task key differs from generated task")
    return _digest({"cases": rows, "answers": answers, "control_instructions": INSTRUCTIONS})


def validate(manifest, record):
    """Check local files without authorizing submission or changing their provenance."""
    tasks_digest(manifest)
    _check(manifest.get("source") == "observed" and _identifier(manifest.get("protocol_id")),
           "Expected an observed protocol")
    fields = {"source", "method", "participant_ref", "artifact_ref", "case_id", "protocol_id",
              "lock_digest", "status", "elapsed_seconds", "answer", "ended_at"}
    _check(record.get("source") == "pending_review" and record.keys() == fields,
           "Only unmodified pending_review records from supervised sessions are eligible")
    bindings = manifest.get("bindings")
    _check(isinstance(bindings, dict) and bindings.keys() == set(METHODS)
           and all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v)
                   for v in [*bindings.values(), manifest.get("lock_digest")])
           and len(set(bindings.values())) == 3, "Invalid release bindings")
    allocation = manifest.get("allocation")
    _check(isinstance(allocation, dict) and len(allocation) == len(METHODS) * len(TYPES)
           and all(_identifier(p) and isinstance(a, dict) for p, a in allocation.items()),
           "Expected 15 pseudonymous assignments")
    expected = [{"method": m, "case_id": case} for m in METHODS for case in TYPES]
    _check(all(slot in allocation.values() for slot in expected), "Invalid allocation")
    participant = record["participant_ref"]
    _check(_identifier(participant) and allocation.get(participant) == {
        "method": record["method"], "case_id": record["case_id"]}, "Incorrect assigned slot")
    _check(record["artifact_ref"] == bindings[record["method"]]
           and all(record[k] == manifest[k] for k in ("protocol_id", "lock_digest")),
           "Record does not match the locked experiment")
    status, elapsed, answer = record["status"], record["elapsed_seconds"], record["answer"]
    _check(status in ("answered", "timeout", "crash", "interrupted"),
           "Withdrawals require separate handling and are never signed by this adapter")
    _check(type(elapsed) in (float, int) and 0 <= elapsed <= 120 and math.isfinite(elapsed)
           and (status == "timeout") == (elapsed == 120), "Invalid session duration")
    if status == "answered":
        _check(isinstance(answer, str) and (answer == "none" or LABEL.fullmatch(answer)),
               "Expected one final time label or none")
    else:
        _check(answer is None, "Unexpected answer for an incomplete session")
    _check(isinstance(record["ended_at"], str), "Invalid session timestamp")
    when = datetime.fromisoformat(record["ended_at"])
    _check(when.tzinfo is not None and when <= datetime.now(timezone.utc), "Invalid session timestamp")
    return when.timestamp()


def _request(port, token, path, payload=None):
    # Direct loopback connection. No proxy, redirect following or URL from disk.
    client = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        data = None if payload is None else json.dumps(payload, allow_nan=False).encode()
        client.request("GET" if data is None else "POST", path, body=data, headers={
            "Authorization": "Bearer " + token, "Content-Type": "application/json"})
        with client.getresponse() as response:
            _check(response.status == 200, f"Local service returned HTTP {response.status}")
            return json.loads(response.read(), object_pairs_hook=_unique)
    finally:
        client.close()


def _preflight(api, mission, manifest, record, ended):
    exp = manifest["protocol_id"]
    freeze = lock = prior = None
    trial_id = _digest([mission, manifest["lock_digest"], record["participant_ref"]])
    request_id = "field-" + trial_id
    cursor = 0
    while True:
        page = api(f"/timeline?after={cursor}")
        for event in page["events"]:
            operation, response = event["operation"], event["response"]
            if operation == "freeze" and response.get("experiment") == exp:
                freeze = event
            elif operation == f"lock/{exp}":
                lock = response
            elif operation == f"trial/{exp}":
                if event["input"]["request_id"] == request_id:
                    prior = event["input"]["expected_revision"]
                elif event["input"]["trial"]["participant_ref"] == record["participant_ref"]:
                    raise ValueError("Participant already recorded through another workflow")
        if page["next_after"] is None:
            break
        _check(page["next_after"] > cursor, "Invalid timeline")
        cursor = page["next_after"]
    _check(freeze and lock and lock["source"] == "observed", "Observed lock not found")
    _check(freeze["input"].get("tasks_digest") == tasks_digest(manifest), "Frozen task rows differ")
    policy = asdict(Policy(**freeze["input"]["policy"]))
    methods = policy["methods"]
    _check(methods.keys() == set(METHODS) and methods["A"] == "V1" and methods["B"] == "B1"
           and policy["source"] == "observed" and policy["control"] == "manual"
           and policy["required_successes"] == 4 and policy["minimum_gain"] == 1
           and policy["seconds_per_success"] == 60 and policy["protocol_id"] == exp
           and policy["answers"] == manifest["answers"]
           and freeze["input"]["control_instructions"] == INSTRUCTIONS, "Wrong frozen policy")
    frozen = _digest([policy, INSTRUCTIONS])
    _check(freeze["response"]["frozen_digest"] == frozen
           and _digest([mission, frozen, manifest["bindings"], manifest["allocation"]]) == lock["lock_digest"]
           and all(lock[k] == manifest[k] for k in ("bindings", "allocation", "lock_digest")),
           "Local manifest differs from server allocation")
    if ended is not None:
        _check(ended - record["elapsed_seconds"] >= lock["locked_at"], "Observation predates lock")
    report = api("/report")
    current = {release["version"]: release["digest"] for release in report["releases"]
               if release["status"] == "verified"}
    _check(all(current.get(methods[arm]) == manifest["bindings"][arm] for arm in ("A", "B"))
           and manifest["bindings"]["manual"] == _digest([methods["manual"], INSTRUCTIONS]),
           "Verified artifacts or manual control no longer eligible")
    results = api(f"/experiments/{exp}/results")
    _check(results["source"] == "observed" and results["lock_digest"] == lock["lock_digest"]
           and not results["suspended"], "Comparison no longer eligible")
    if prior is None:
        _check(results["decision"] == "unknown", "Comparison is closed")
    return trial_id, request_id, prior


def submit(mission, manifest, record, *, approved, assisted, violation, consent_ref, port=8000,
           replacement_ref=None):
    """Sign only an explicitly reviewed session. Returns a minimal private receipt."""
    _check(approved is True and type(assisted) is bool and type(violation) is bool,
           "Explicit approval and both observation flags required")
    _check(isinstance(mission, str) and re.fullmatch("[a-f0-9]{32}", mission), "Invalid mission ID")
    _check(type(port) is int and 1 <= port <= 65535, "Invalid local service port")
    _check(_identifier(consent_ref), "Expected a pseudonymous consent receipt reference")
    ended = validate(manifest, record)
    if replacement_ref is not None:
        _check(record["status"] == "interrupted" and _identifier(replacement_ref)
               and replacement_ref not in manifest["allocation"], "Invalid replacement")
    token = os.environ.get("BUILDSTENCIL_TOKEN", "")
    secret = os.environ.get("BUILDSTENCIL_OBSERVER_KEY", "")
    _check(token.isascii() and token.isalnum() and len(token) >= 24 and len(secret) >= 32
           and secret != token, "Configure distinct service and observer credentials")

    def api(path, payload=None):
        return _request(port, token, f"/missions/{mission}" + path, payload)

    state = api("")
    trial_id, request_id, prior = _preflight(api, mission, manifest, record, ended)
    trial = {k: record[k] for k in ("protocol_id", "case_id", "participant_ref", "artifact_ref", "method",
                                    "elapsed_seconds", "answer", "status")}
    trial.update(source="observed", trial_id=trial_id, assisted=assisted,
                 violation=violation, observed_at=record["ended_at"])
    body = {"observer": "local", "consent_ref": consent_ref, "trial": trial,
            "request_id": request_id, "expected_revision": prior if prior is not None else state["revision"]}
    if replacement_ref is not None:
        body["replacement_ref"] = replacement_ref
    body["signature"] = sign_observation(secret, mission, record["lock_digest"], body)
    response = api(f"/experiments/{record['protocol_id']}/trials", body)
    return {"revision": response["revision"], "decision": response["result"]["decision"],
            "suspended": bool(response["result"]["suspended"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--digest", type=Path, help="Print the task digest before protocol freeze")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--record", type=Path)
    parser.add_argument("--mission")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--submit", action="store_true", help="Prompt for manual approval and send to loopback")
    args = parser.parse_args()
    try:
        if args.digest and not any((args.manifest, args.record, args.mission, args.submit)):
            print(tasks_digest(_read(args.digest)))
            return
        if args.digest or not args.manifest or not args.record or not args.mission:
            parser.error("Provide --digest alone or --mission, --manifest and --record together")
        _check(re.fullmatch("[a-f0-9]{32}", args.mission), "Invalid mission ID")
        record, manifest = _read(args.record), _read(args.manifest)
        validate(manifest, record)
        print("Local file checks passed. No submission yet.")
        if args.submit:
            consent = input("Pseudonymous consent receipt reference: ").strip()
            assisted = input("Was assistance provided? [yes/no] ").strip()
            violation = input("Was false unanimity presented? [yes/no] ").strip()
            _check(assisted in ("yes", "no") and violation in ("yes", "no"), "Answer yes or no")
            ok = input("I verified consent, allocation, release, presentation and final record [type approve] ")
            receipt = submit(args.mission, manifest, record, port=args.port, approved=ok == "approve",
                             consent_ref=consent, assisted=assisted == "yes", violation=violation == "yes")
            print(json.dumps(receipt))
    except (OSError, HTTPException, KeyError, TypeError, EOFError, ValueError) as exc:
        if isinstance(exc, ValueError) and not isinstance(exc, (UnicodeError, json.JSONDecodeError)):
            parser.error(str(exc))
        parser.error("Unable to process the local input or service response")


if __name__ == "__main__":
    main()
