"""Dynamic project contracts and specialist teams inside the existing mission gates."""
import json
import re
from pathlib import Path

from buildstencil.agents import AgentError, validate_response
from buildstencil.missions import text_field
from buildstencil.projects import validate_checks, validate_files
from buildstencil.runtimes import detect_runtime, runtime_prompt
from buildstencil.strategy import select_strategy
from buildstencil.tasks import validate_plans
from buildstencil.worktrees import validate_snapshot


def tool_settings(body, kind):
    if body.get("runtime", "auto") not in ("auto", "python") or "contract" in body:
        raise ValueError("Tools use Python and exact examples")
    examples = body.get("examples")
    if not isinstance(examples, list) or not 2 <= len(examples) <= 8:
        raise ValueError("Supply two to eight tool examples")
    checks = []
    for n, row in enumerate(examples):
        if (not isinstance(row, dict) or set(row) != {"input", "output"}
                or not all(isinstance(v, str) for v in row.values())):
            raise ValueError("Tool examples require text input and output")
        checks.append(dict(id=f"example-{n}", method="POST", path="/run", status=200,
                           body_json=json.dumps({"input": row["input"]}), body_contains=[],
                           json_nonempty=[], json_equals=json.dumps({"output": row["output"]})))
    if len({c["body_json"] for c in checks}) != len(checks):
        raise ValueError("Use distinct tool inputs")
    adapter = Path(__file__).with_name("_tool_adapter.py").read_text(encoding="utf8")
    if kind == "library":
        adapter = adapter.replace('MODE = "cli"', 'MODE = "library"')
    seed = body.get("seed", {})
    if not isinstance(seed, dict) or "app.py" in seed:
        raise ValueError("The tool test adapter is reserved")
    signature = ("Read all stdin once and write exact stdout. Exit with status zero." if kind == "cli"
                 else "Expose transform(text: str) -> str with no import-time I/O.")
    interface = ("Create tool.py, a Python standard-library " + kind + ". " + signature +
                 " app.py already supplies the /run HTTP test adapter. Never modify it. "
                 "The adapter maps input to the tool and captures output including final newlines.")
    return dict(body, runtime="python", seed={**seed, "app.py": adapter},
                contract=dict(interface=interface, checks=checks, journey=[]))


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
    history = body.get("learn_from", [])
    if (not isinstance(history, list) or len(history) > 12
            or any(not isinstance(i, str) or not re.fullmatch("[0-9a-f]{32}", i) for i in history)
            or len(set(history)) != len(history)):
        raise ValueError("Select up to twelve distinct prior mission IDs")
    kind = body.get("kind", "web")
    if kind in ("cli", "library"):
        body = tool_settings(body, kind)
    elif "examples" in body:
        raise ValueError("Examples are for CLI and library projects")
    runtime = body.get("runtime", "auto")
    limit = body.get("repair_limit", 2)
    if kind not in ("web", "api", "cli", "library") or runtime not in ("auto", "python", "node", "flask", "sqlite"):
        raise ValueError("Choose web, api, cli or library on a supported runtime")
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
        if runtime == "sqlite" and stack == "python":
            stack = runtime
        if runtime not in ("auto", stack):
            raise ValueError("Runtime must match imported snapshot")
        runtime = stack
    return dict(kind=kind, runtime=runtime, seed=seed, repair_limit=limit, learn_from=history,
                contract=contract(body["contract"], "web" if kind == "web" else "api") if "contract" in body else None)


def strategy_for(brief, report=None):
    selected = select_strategy(dict(brief, deliverable="web"), report)
    if selected["route"] != "web":
        return selected
    count = selected["max_candidates"]
    minimum = 3 + int(not brief["contract"]) + 3 * count + 2 * int(brief.get("auto_challenge", False))
    if brief["limits"]["max_agent_calls"] < minimum:
        return dict(selected, route="investigation", runtime=None,
                    rationale="Not enough calls for research, team planning, building and review.")
    return dict(selected, kind=brief["kind"], calls_required=minimum,
                roles=["analyst", "researcher", "critic", "organizer", "independent reviewer"],
                specialists=[], max_tasks_per_arm=8,
                tradeoffs={"python": "No third-party packages. Implement HTTP routing explicitly.",
                           "sqlite": "Python sqlite3 with temporary test storage and a persistent staging volume.",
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
    if brief["kind"] in ("cli", "library"):
        entry = "tool.py"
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
    if entry == "tool.py" and ("app.py" in assigned or "tool.py" not in assigned):
        raise ValueError("Assign tool.py and preserve the reserved adapter app.py")
    if "stencil-sqlite-v1" in context.get("runtime", "") and "storage.txt" not in assigned | files.keys():
        raise ValueError("Assign storage.txt with the SQLite marker")
    validate_snapshot(files | {name: "#" for name in assigned}, complete=True)
    validate_plans({"candidate": tasks})
    # Every builder sees its protocols, never its rival or the held-out cases.
    roster = [{k: t[k] for k in ("id", "role", "owns", "brief")} for t in tasks]
    return [dict(t, brief=json.dumps({"role": t["role"], "assignment": t["brief"],
                                       "team": roster, "requirements": context["requirements"],
                                       "organization": proposal["rationale"]})) for t in tasks]
