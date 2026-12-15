"""One shared benchmark per adaptive task. Keep challenge inputs outside agent briefs."""
import json
from contextlib import closing

from buildstencil.projects import validate_checks
from buildstencil.research import digest


def latest_output(store, mid, kind):
    """Authenticated owner view. Always identify the revision that produced the output."""
    with closing(store.connect()) as db:
        store._mission(db, mid)
        for row in db.execute("""SELECT revision, response FROM mission_events
                                 WHERE mission_id=? AND operation='checkpoint' ORDER BY revision DESC""", (mid,)):
            details = json.loads(row["response"]).get("details", {})
            if kind in details:
                return {"revision":row["revision"], kind:details[kind]}
    raise LookupError("No output of this type yet")


def validate_benchmark(rows):
    if rows is None:
        return []
    if not isinstance(rows, list) or not 2 <= len(rows) <= 7:
        raise ValueError("Give two to seven distinct input and result pairs")
    seen = set()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"input", "result"}
                or any(not isinstance(x, str) or not x.strip() or len(x) > 1200 for x in row.values())
                or len(json.dumps(row)) > 3900 or row["input"].strip() in seen):
            raise ValueError("Each case needs a distinct nonempty input and a nonempty result")
        seen.add(row["input"].strip())
    return rows


def shared_contract(brief, agent, runtime):
    node = brief["runtime"] == "node"
    language = ("logic.js exports {solve} using CommonJS. app.js uses require('./logic.js')."
                if node else "logic.py defines solve(text). app.py imports solve from logic.")
    interface = (
        'Serve GET / with index.html, GET /healthz with status 200. '
        'POST /solve receives {"input":"text"} and returns {"result":"text"} as JSON. '
        'Reject missing, non-string and blank input with HTTP 400. '
        'solve(text) returns the result string. ' + language +
        ' Use textarea #rows, submit button #submit, visible result #result. Show the complete '
        'exact result as text, including line breaks. Include helpful errors and a keyboard-accessible UI. '
        'Both approaches must produce the same canonical answer. Differentiate their workflow.'
    )
    rows = brief["benchmark"]
    if not rows:
        plan = agent("project_planner", {"runtime":runtime, "request": json.dumps({
            "problem":brief["problem"],"objective":brief["objective"],"constraints":brief["constraints"],
            "success_metric":brief["success_metric"],"interface":interface,
            "instruction":"Provide three distinct successful POST /solve checks with exact input and result strings. "
                          "Use short, independently solvable examples. Reject out-of-scope tasks."})})
        if not plan["in_scope"]:
            raise ValueError("Task does not fit the available runtime")
        rows = []
        for c in validate_checks(plan["checks"]):
            if c["method"]=="POST" and c["path"]=="/solve" and c["status"]==200 and c["json_equals"]:
                body = json.loads(c["body_json"])
                if isinstance(body, dict) and set(body)=={"input"}:
                    rows.append({"input": body["input"], "result": json.loads(c["json_equals"]).get("result")})
        validate_benchmark(rows)
    checks = []
    for number, row in enumerate([*rows, {"input":""}]):
        checks.append(dict(id=f"case-{number}", method="POST", path="/solve",
                           body_json=json.dumps({"input":row["input"]}), status=200 if row["input"] else 400,
                           body_contains=[],json_equals=json.dumps({"result":row["result"]}) if row["input"] else "",
                           json_nonempty=[]))
    hidden = rows[1:]
    return {"checks":validate_checks(checks),"holdout_ids":[c["id"] for c in checks[1:-1]],
            "interface":interface,"journey":[["fill","rows",hidden[-1]["input"]],["click","submit"],
                                             ["expect","result",hidden[-1]["result"]]]}


def experiment_context(store, mid):
    """Select the newest material outcome. Never pass identifiable trial rows to builders."""
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        locked = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='trial_experiments'").fetchone():
            locked = db.execute("""SELECT revision, policy FROM trial_experiments
                                    WHERE mid=? AND locked_at IS NOT NULL
                                    AND json_extract(policy,'$.source')='observed'
                                    AND decision IS NULL ORDER BY revision DESC LIMIT 1""",(mid,)).fetchone()
        events = db.execute("""SELECT operation,revision,response FROM mission_events WHERE mission_id=?
                               AND (operation='checkpoint' OR operation LIKE 'trial/%')
                               ORDER BY revision DESC""", (mid,))
        plan = outcome = None
        for event in events:
            data = json.loads(event["response"])
            if event["operation"] == "checkpoint":
                if not plan and data.get("details",{}).get("plan"):
                    plan = data["details"]["plan"]
            elif not outcome:
                result = data["result"]
                if result["source"] == "observed":
                    scores = result["scores"]
                    outcome = {"decision":result["decision"],"reason":result["reason"],
                               "slots_missing":sum(len(s["missing"]) for s in scores.values()),
                               "errors":sum(s["errors"] for s in scores.values()),
                               "timeouts":sum(s["timeouts"] for s in scores.values()),
                               "assisted":sum(s["assisted"] for s in scores.values()),
                               "violations":sum(s["violations"] for s in scores.values()),
                               "revision":event["revision"]}
            if plan and outcome:
                break
    if locked and not (outcome and outcome["violations"]):
        policy = json.loads(locked["policy"])
        outcome = {"revision":locked["revision"], "decision":"unknown","violations":0,
                   "slots_missing":len(policy["answers"])*len(policy["methods"])}
    return plan, outcome


def technical_decision(builds, benchmark):
    verified = sorted(k for k,v in builds.items() if v["status"]=="verified")
    return {"benchmark_digest":digest(benchmark["checks"]), "checks":len(benchmark["checks"]),
            "withheld":len(benchmark["holdout_ids"]), "verified":verified,
            "failed":sorted(set(builds)-set(verified)), "source":"technical",
            "decision":"compare_in_field" if len(verified)==len(builds) else "repair",
            "promotion":None}

