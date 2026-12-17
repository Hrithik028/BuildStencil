"""Freeze independently audited checks before dispatching either team."""
from contextlib import closing
import json

from buildstencil.agents import validate_response
from buildstencil.projects import validate_checks
from buildstencil.research import digest


def request_key(check):
    return (check["method"], check["path"], json.dumps(json.loads(check["body_json"]), sort_keys=True)
            if check["body_json"] else "")


def load(store, mid):
    with closing(store.connect()) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS automatic_challenges(
            mid TEXT PRIMARY KEY REFERENCES missions(id), data TEXT NOT NULL, checksum TEXT NOT NULL)""")
        row = db.execute("SELECT data, checksum FROM automatic_challenges WHERE mid=?", (mid,)).fetchone()
    if not row:
        return None
    data = json.loads(row[0])
    if digest(data) != row[1]:
        raise ValueError("Frozen challenge changed")
    return data


def prepare(store, lease, benchmark, agent):
    saved = load(store, lease.mid)
    if saved:
        if saved["benchmark"] != benchmark:
            raise ValueError("Benchmark differs from frozen challenge")
        return saved
    brief = lease.brief
    spec = dict(problem=brief["problem"], kind=brief["kind"], constraints=brief["constraints"],
                interface=benchmark["interface"])
    proposal = validate_response("challenge_writer", agent("challenge_writer", dict(
        spec, existing=benchmark["checks"])))
    if not proposal["in_scope"]:
        return None
    checks = validate_checks(proposal["checks"])
    used = {request_key(c) for c in benchmark["checks"]}
    tools = brief["kind"] in ("cli", "library")
    for check in checks:
        key = request_key(check)
        if key in used:
            raise ValueError("Challenge repeated a request")
        used.add(key)
        if tools:
            args = json.loads(check["body_json"] or "{}")
            expected = json.loads(check["json_equals"] or "{}")
            if (key[:2] != ("POST", "/run") or check["status"] != 200
                    or not isinstance(args, dict) or set(args) != {"input"} or not isinstance(args["input"], str)
                    or set(expected) != {"output"} or not isinstance(expected["output"], str)):
                raise ValueError("Invalid tool challenge")
    audit = validate_response("challenge_auditor", agent("challenge_auditor", dict(spec, checks=checks)))
    if not audit["approved"]:
        return None
    data = dict(benchmark=benchmark, checks=checks)
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        lease._current(db)
        db.execute("INSERT INTO automatic_challenges VALUES (?,?,?)",
                   (lease.mid, json.dumps(data), digest(data)))
    return data
