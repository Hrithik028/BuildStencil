"""Dynamic project contracts and specialist teams inside the existing mission gates."""
import json
import re

from buildstencil.agents import AgentError, validate_response
from buildstencil.missions import text_field
from buildstencil.projects import validate_checks, validate_files
from buildstencil.runtimes import detect_runtime, runtime_prompt
from buildstencil.strategy import select_strategy
from buildstencil.tasks import validate_plans
from buildstencil.worktrees import validate_snapshot


def contract(raw, kind):
    if not isinstance(raw, dict) or set(raw) != {"interface", "checks", "journey"}:
        raise ValueError("Supply an interface, HTTP checks and browser journey")
    interface = text_field(raw["interface"], "interface", 4000)
    try:
        checks = validate_checks(raw["checks"])
    except AgentError as exc:
        raise ValueError(str(exc)) from exc
    if not any(200 <= c["status"] < 300 and
               (c["body_contains"] or c["json_nonempty"] or json.loads(c["json_equals"] or "{}"))
               for c in checks[1:]):
        raise ValueError("Include a held-out success assertion after the public check")
    if any(not re.fullmatch(r"/[a-zA-Z0-9_./-]*", check["path"]) for check in checks):
        raise ValueError("Use routes supported by the local preview gateway")
    steps = raw["journey"]
    if not isinstance(steps, list) or len(steps) > 12 or (kind == "api" and steps):
        raise ValueError("APIs use no browser steps. Web journeys allow up to twelve.")
    for step in steps:
        if (not isinstance(step, list) or len(step) not in (2, 3)
                or not all(isinstance(s, str) and 0 < len(s) <= 1024 for s in step)
                or step[0] not in ("click", "fill", "expect")
                or (step[0] == "click") != (len(step) == 2)
                or not re.fullmatch("[a-z][a-z0-9_-]{0,63}", step[1])):
            raise ValueError("Invalid browser action")
    if kind == "web" and (not steps or steps[-1][0] != "expect" or not steps[-1][2].strip()):
        raise ValueError("Require a final visible result")
    return dict(kind=kind, interface=interface, checks=checks, journey=steps,
                holdout_ids=[c["id"] for c in checks[1:]])


def settings(body):
    kind = body.get("kind", "web")
    runtime = body.get("runtime", "auto")
    limit = body.get("repair_limit", 2)
    if kind not in ("web", "api") or runtime not in ("auto", "python", "node", "flask"):
        raise ValueError("Use web or api on an available runtime")
    if type(limit) is not int or not 0 <= limit <= 3:
        raise ValueError("Choose zero to three repair rounds")
    seed = body.get("seed", {})
    if not isinstance(seed, dict):
        raise ValueError("Supply an explicit snapshot of source files")
    if seed:
        try:
            validate_files([dict(path=k, contents=v) for k, v in seed.items()])
        except AgentError as exc:
            raise ValueError(str(exc)) from exc
        stack = detect_runtime(seed)
        if runtime not in ("auto", stack):
            raise ValueError("Runtime must match imported snapshot")
        runtime = stack
    return dict(kind=kind, runtime=runtime, seed=seed, repair_limit=limit,
                contract=contract(body["contract"], kind) if "contract" in body else None)


def strategy_for(brief, report=None):
    selected = select_strategy(dict(brief, deliverable="web"), report)
    if selected["route"] != "web":
        return selected
    count = selected["max_candidates"]
    minimum = 3 + int(not brief["contract"]) + 3 * count
    if brief["limits"]["max_agent_calls"] < minimum:
        return dict(selected, route="investigation", runtime=None,
                    rationale="Not enough calls for research, team planning, building and review.")
    return dict(selected, kind=brief["kind"], calls_required=minimum,
                roles=["analyst", "researcher", "critic", "organizer", "independent reviewer"],
                specialists=[], max_tasks_per_arm=8,
                tradeoffs={"python": "No third-party packages. Implement HTTP routing explicitly.",
                           "node": "Shared JavaScript across client and server. Built-in modules only.",
                           "flask": "Concise routing and JSON handling. Requires a prepared wheel image."})


def design(brief, runtime, agent):
    if brief["contract"]:
        return brief["contract"]
    context = {key: brief[key] for key in ("problem", "objective", "constraints", "kind", "success_metric")}
    result = validate_response("architect", agent("architect", dict(context, runtime=runtime_prompt(runtime))))
    if not result["supported"]:
        return None
    journey = result["journey"]
    if not isinstance(journey, list) or any(not isinstance(s, dict)
            or set(s) != {"action", "target", "value"} for s in journey):
        raise ValueError("Malformed browser contract")
    steps = [[s["action"], s["target"]] + ([] if s["action"] == "click" else [s["value"]])
             for s in journey]
    return contract(dict(interface=result["interface"], checks=result["checks"], journey=steps), brief["kind"])


def organize(brief, runtime, spec, max_tasks, agent, files, *, replan=False):
    entry = "app.js" if runtime == "node" else "app.py"
    context = dict(requirements=spec, runtime=runtime_prompt(runtime), entry=entry,
                   kind=brief["kind"], existing_files=sorted(files), max_tasks=max_tasks)
    for attempt in range(2 if replan else 1):
        proposal = agent("organizer", context)
        try:
            return _tasks(validate_response("organizer", proposal), context, files)
        except (ValueError, AgentError) as error:
            if not replan or attempt:
                raise
            context = dict(context, rejected_plan=proposal, correction=str(error)[:250])


def _tasks(proposal, context, files):
    entry = context["entry"]
    tasks = proposal["tasks"]
    if not 1 <= len(tasks) <= context["max_tasks"]:
        raise ValueError("Team exceeds its budget")
    assigned = set()
    for task in tasks:
        paths = task["owns"]
        if (not re.fullmatch("[a-z][a-z0-9-]{0,39}", task["id"]) or task["id"] == "repair"
                or len(task["role"]) > 100 or len(paths) != len(set(paths)) or assigned.intersection(paths)):
            raise ValueError("Invalid specialist ID or duplicate file ownership")
        assigned.update(paths)
    if entry not in assigned | files.keys() or (entry == "app.js" and "app.py" in assigned):
        raise ValueError("Team omitted or changed the runtime entry point")
    validate_snapshot(files | {name: "#" for name in assigned}, complete=True)
    validate_plans({"candidate": tasks})
    # Every builder sees its protocols, never its rival or the held-out cases.
    roster = [{k: t[k] for k in ("id", "role", "owns", "brief")} for t in tasks]
    return [dict(t, brief=json.dumps({"role": t["role"], "assignment": t["brief"],
                                       "team": roster, "requirements": context["requirements"],
                                       "organization": proposal["rationale"]})) for t in tasks]
