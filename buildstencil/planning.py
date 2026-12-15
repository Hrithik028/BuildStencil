"""Translate evidence into comparable interventions and freeze a bounded experiment."""

import re
from copy import deepcopy
from dataclasses import asdict, is_dataclass

from buildstencil.projects import validate_checks
from buildstencil.research import digest


def _prototypes(problem):
    # Deterministic starting hypotheses for offline operation. These are conjectures.
    if re.search(r"\b(recipes?|servings?|ingredients?|cooks?|scaling)\b", problem, re.I):
        return [
            ("Arithmetic errors delay scaling.", "Calculate scaled quantities automatically.",
             "The user still miscalculates portions or units after using the calculator."),
            ("Hidden proportions make scaling hard.", "Show a visual ratio table with quantities per serving.",
             "Users cannot read the right proportions or take longer to finish."),
        ]
    if re.search(r"\b(schedule|scheduling|group|meeting|slots?|availability|replies)\b", problem, re.I):
        return [
            ("Computing the overlap causes errors.", "Calculate common options automatically from replies.",
             "Correcting input costs more time than computing the overlap manually."),
            ("Scrolling between replies slows comparison.", "Align all replies in a labelled grid.",
             "The grid still leads to mistakes or slower decisions."),
        ]
    return [
        ("Repeating manual steps slows completion.", "Automate one repeatable step in the current workflow.",
         "Time saved is lost correcting errors."),
        ("Scattered information delays decisions.", "Present the inputs in one structured comparison view.",
         "The aligned view fails to reduce incorrect answers or time."),
    ]


def select_alternatives(problem, evidence, proposals=None, proceed=True):
    """Preserve competing explanations and make reasons for deferral observable."""
    active = [s for s in evidence if s["status"] == "available"]
    ids = sorted(x["id"] for x in active)
    critical = [s["id"] for s in evidence if s["critical"] and s["status"] != "duplicate"]
    waiting = sorted(x["id"] for x in active if re.search(
        r"missing repl|incomplete repl|waiting for|no response|haven.t replied|missing response|still waiting",
        x["text"], re.I,
    ))
    relevant = sorted(set(ids) - set(waiting))
    gaps = []
    hypotheses = [{
        "id": "H0", "arm": "manual", "status": "control", "prediction": "The current workflow suffices.",
        "falsifier": "A comparable intervention exceeds the control by the agreed margin.",
        "intervention": "Keep the current workflow.", "sources": ids, "task": problem,
    }]
    if waiting:
        hypotheses.append({
            "id": "HC", "arm": None, "status": "deferred", "sources": waiting,
            "prediction": "The delay is primarily collecting replies.",
            "intervention": "Try a structured reply request before building a comparison tool.",
            "falsifier": "Most of the delay comes after the last reply.",
            "task": "Measure time from initial request to last reply.",
        })
        gaps.append("What share of the delay occurs before all replies arrive?")
    offline = proposals is None
    if offline:
        proposals = []
        # Prefer directly relevant evidence. These offline suggestions are
        # provisional, so a contextual source is never proof of a causal claim.
        patterns = (r"overlap|count|calculate|fraction|scale|quantity|\[\[",
                    r"scroll|align|view|track|compare|ratio")
        for index, (prediction, intervention, falsifier) in enumerate(_prototypes(problem)):
            if relevant:
                matches = sorted(x["id"] for x in active if x["id"] in relevant
                                 and re.search(patterns[index], x["text"], re.I))
                proposals.append({"prediction": prediction, "intervention": intervention,
                                  "falsifier": falsifier, "task": problem,
                                  "source_id": (matches or relevant)[0]})
    for arm, proposal in zip(("A", "B"), proposals):
        if proposal["task"] != problem or proposal["source_id"] not in ids:
            raise ValueError("Interventions must share the task and cite retrieved evidence")
        hypotheses.append({
            "id": "H" + arm, "arm": arm, "sources": [proposal["source_id"]],
            "basis": "offline_conjecture" if offline else "agent_proposal",
            "status": "shortlisted", "task": problem,
            **{k: proposal[k] for k in ("prediction", "intervention", "falsifier")},
        })
    interventions = {p["intervention"].casefold().strip() for p in proposals}
    if not ids or not set(critical).issubset(ids):
        decision, reason = "needs_input", "Supply current evidence for the affected task."
    elif waiting and len(waiting) >= len(relevant):
        decision, reason = "needs_input", "Confirm the collection-delay metric before building comparison tools."
    elif not proceed:
        decision, reason = "research_only", "The critic found an unresolved objection. Investigate it first."
    elif len(interventions) != 2:
        decision, reason = "research_only", "Seek two distinct interventions or test the current method alone."
    else:
        decision, reason = "build", "Compare two reversible interventions against the same current workflow."
    briefs = {}
    for h in hypotheses:
        if h["status"] == "shortlisted":
            if decision == "build":
                briefs[h["arm"]] = f'{h["task"]} {h["intervention"]} Check for this risk. {h["falsifier"]}'
            else:
                h["status"] = "deferred"
    return {"decision": decision, "rationale": reason, "hypotheses": hypotheses, "briefs": briefs,
            "gaps": gaps, "critical": critical}


def freeze_plan(report, policy, candidates, *, budget=60, constraints=()):
    """Copy and hash the complete internal protocol. Give builders only builder_input().

    candidates maps each arm to checks, holdout_ids and optional interface, tasks,
    and addressed evidence IDs in sources. Reserve review before allocating builds.
    """
    if report["decision"] != "build":
        raise ValueError("The current research does not support a build")
    if is_dataclass(policy):
        policy = asdict(policy)
    if not isinstance(policy, dict) or not policy:
        raise ValueError("Supply the outcome and case bank")
    if policy.get("problem", report["problem"]) != report["problem"]:
        raise ValueError("Changing the mission goal requires a new investigation")
    if not candidates or set(candidates) - report["briefs"].keys():
        raise ValueError("Unknown experiment candidate")
    if "methods" in policy and set(policy["methods"]) != {policy["control"], *candidates}:
        raise ValueError("Candidates must match the outcome policy")
    if type(budget) is not int or budget < 3 * len(candidates) + 1:
        raise ValueError("Reserve a build, review and evaluation per candidate and one handoff")
    if not isinstance(constraints, (tuple, list)) or any(not isinstance(c, str) for c in constraints):
        raise ValueError("Supply constraints as a list of strings")
    per_team = (budget - 1) // len(candidates) - 2
    source_ids = {s["id"] for s in report["evidence"] if s["status"] == "available"}
    addressed = set()
    teams = {}
    for arm, raw in candidates.items():
        candidate = deepcopy(raw)
        checks = validate_checks(candidate["checks"])
        holdouts = set(candidate.get("holdout_ids", []))
        if not holdouts or not holdouts < {c["id"] for c in checks}:
            raise ValueError("Keep separate public checks and independent holdouts")
        hypothesis = next(h for h in report["hypotheses"] if h["arm"] == arm)
        refs = set(candidate.get("sources", [])) | set(hypothesis["sources"])
        if not refs <= source_ids:
            raise ValueError("Unknown evidence reference")
        # A citation alone is insufficient. The contract author must explicitly
        # mark which critical sources these requirements address.
        addressed.update(candidate.get("sources", []))
        public = [c for c in checks if c["id"] not in holdouts]
        candidate.setdefault("interface", sorted({c["method"] + " " + c["path"] for c in public}))
        candidate.setdefault("tasks", [
            {"id": "logic", "owns": ["logic.py"], "depends_on": []},
            {"id": "ui", "owns": ["index.html"], "depends_on": []},
            {"id": "server", "owns": ["app.py"], "depends_on": ["logic", "ui"]},
        ])
        candidate.update(sources=sorted(refs), brief=report["briefs"][arm], hypothesis=hypothesis["id"])
        teams[arm] = candidate
    if set(report["critical"]) - addressed:
        raise ValueError("A critical finding was omitted")
    plan = {
        "problem": report["problem"], "evidence_digest": report["digest"],
        "policy": deepcopy(policy), "constraints": list(constraints), "candidates": teams,
        "budgets": {arm: per_team for arm in teams}, "review_reserved": 2 * len(teams),
        "handoff_reserved": budget - (per_team + 2) * len(teams),
    }
    return {**plan, "digest": digest(plan)}


def builder_input(plan, arm):
    """Return only public information about this team, never the case bank or holdout inputs."""
    if plan["digest"] != digest({k: v for k, v in plan.items() if k != "digest"}):
        raise ValueError("The frozen plan was modified")
    team = plan["candidates"][arm]
    return deepcopy({
        "brief": team["brief"], "interface": team["interface"], "constraints": plan["constraints"],
        "checks": [c for c in team["checks"] if c["id"] not in team["holdout_ids"]],
        "tasks": team["tasks"],
    })
