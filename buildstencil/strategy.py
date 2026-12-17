"""Deterministic routing and task selection for owner-approved adaptive briefs.

Only owner requirements may select an execution environment. Research can defer
a build, but a retrieved passage cannot authorize a different stack or budget.
"""

import re


_WEB = r"\b(?:website|web|app|application|api|browser|dashboard|calculator|form|tool|software|prototype|automate|convert|extract|sort|transform|summari[sz]e|parser)\b"
_MANUAL = r"\b(?:manual process|paper[- ]based|non[- ]software|no[- ](?:app|software|code)|without (?:an? )?(?:app|software|code))\b"
_PROCESS = r"\b(?:checklist|procedure|playbook|runbook|sop|template|worksheet|workflow guide)\b"
_INVESTIGATE = r"\b(?:investigate|research only|understand why|diagnose|study why|identify the cause|compare existing|explore why|find out why)\b"
_UNSUPPORTED = (r"\b(?:native (?:mobile |desktop |ios |android )?(?:app|application)|android app|ios app|"
                r"firmware|embedded device|browser extension|wearable|arduino|physical prototype|"
                r"electron app|windows executable|macos app|mobile[- ]only|gpu[- ]only)\b")
_NODE = r"\b(?:node(?:\.?js)?|javascript|commonjs)\b"
_PYTHON = r"\bpython(?:3)?\b"
_FLASK = r"\bflask\b"
_PLAIN = r"\b(?:standard library only|stdlib only|no (?:third.party |external )?(?:packages|dependencies|frameworks)|dependency.free)\b"
_ACCESS = r"\b(?:wcag|accessibility|accessible|screen reader|keyboard|low vision|visually impaired|dyslexia)\b"
_MATH = r"\b(?:amounts?|quantities|calculate|calculator|ratio|unit[s]?|decimal[s]?|totals?|fractions?|scaling|arithmetic|rounding)\b"
_DATA = r"\b(?:csv|tsv|json|tabular|table[s]?|columns?|deduplicate|duplicates?|parsing|parser|records?)\b"
_PRIVACY = r"\b(?:private|privacy|sensitive|redact|anonymous|confidential|no storage|local.only)\b"


def _runtime(brief, request):
    """Resolve stack conflicts before looking at optional skill preferences."""
    selected = brief.get("runtime", "auto")
    skills = " ".join(brief.get("skills", [])).casefold()
    possible = {"python", "node", "flask"}
    if selected == "sqlite":
        possible.add("sqlite")
    for pattern, choices in ((_NODE, {"node"}), (_PYTHON, {"python", "flask", "sqlite"}), (_FLASK, {"flask"})):
        negative = r"\b(?:no|avoid|without|exclude|do not use)\s+" + pattern
        if re.search(negative, request):
            possible -= choices
        positive = re.sub(negative, "", request)
        if re.search(pattern, positive):
            possible &= choices
    if re.search(_PLAIN, request):
        possible.discard("flask")
    if selected != "auto":
        possible &= {selected}
    if not possible:
        return None, "The requested runtime conflicts with another requirement. Resolve the stack constraints first."
    preferences = [("flask", _FLASK), ("node", _NODE), ("python", _PYTHON)]
    for name, pattern in preferences:
        if name in possible and re.search(pattern, skills):
            return name, "The runtime fits the stated constraints and available skills."
    runtime = next(name for name in ("python", "node", "flask", "sqlite") if name in possible)
    return runtime, ("The runtime satisfies the requested stack and constraints." if len(possible) == 1
                     else "The standard Python runtime covers the task without additional dependencies.")


def _route(brief, request):
    requested = brief.get("deliverable", "auto")
    if requested in ("investigation", "process"):
        return requested
    if requested == "web" and re.search(_MANUAL, request):
        return "unsupported"
    if re.search(_UNSUPPORTED, request):
        return "unsupported"
    if requested == "web":
        return "web"
    if re.search(_INVESTIGATE, request):
        return "investigation"
    if re.search(_MANUAL, request):
        return "process"
    if re.search(_WEB, request) or brief.get("runtime", "auto") != "auto" or brief.get("benchmark"):
        return "web"
    if re.search(_PROCESS, request):
        return "process"
    return "investigation"


def select_strategy(brief, report=None):
    """Route a validated brief and reserve the first-pass call cost of each arm."""
    goal = brief.get("objective") or brief["problem"]
    constraints = list(brief.get("constraints", []))
    request = "\n".join([brief["problem"], goal, *constraints]).casefold()
    audience = brief.get("audience") or "the intended user"
    metric = brief.get("success_metric") or "Record task completion, elapsed time and mistakes."
    route = _route(brief, request)
    limits = brief["limits"]
    strategy = {
        "route": route, "runtime": None, "constraints": constraints, "objective": goal,
        "audience": audience, "success_metric": metric,
        "objectives": [f"Observe how {audience} handles the task today.", goal, metric],
        "roles": ["analyst", "researcher", "critic"], "specialists": [],
        "max_candidates": 0, "max_tasks_per_arm": 0, "calls_required": 0,
    }
    if route == "unsupported":
        return dict(strategy, rationale="This requires a target beyond the available local HTTP runtimes.")
    if route == "process":
        return dict(strategy, roles=["workflow analyst", "process designer", "observer"],
                    rationale="A reusable manual procedure can be tested in the current workflow.")
    if route == "investigation":
        return dict(strategy, rationale="Investigate the cause before choosing a software intervention.")
    runtime, reason = _runtime(brief, request)
    if not runtime:
        return dict(strategy, route="unsupported", rationale=reason)
    if report and report.get("decision") in ("needs_input", "research_only"):
        return dict(strategy, route="investigation",
                    rationale="The latest evidence requires review before committing to a build.")

    # Three research sessions, one shared challenge planner, one spare. Each
    # candidate gets the same implementation allowance and one reviewer.
    available = limits["max_agent_calls"] - 5
    count = min(2, limits["max_candidates_per_experiment"], available // 2)
    if count < 1:
        return dict(strategy, route="investigation",
                    rationale="Insufficient calls for a complete implementation and independent review.")
    needs = " ".join([request, audience, *brief.get("skills", [])]).casefold()
    specialists = []
    for pattern, role in ((_MATH, "numerical analyst"), (_DATA, "data engineer"),
                          (_ACCESS, "accessibility specialist"), (_PRIVACY, "privacy reviewer")):
        if re.search(pattern, needs):
            specialists.append(role)
    extra = int("accessibility specialist" in specialists) + int("privacy reviewer" in specialists)
    size = min(3 + extra, available // count - 1)
    implementation = {1: ["full-stack developer"], 2: ["backend developer", "interface designer"]}
    roles = [*strategy["roles"], "experiment planner",
             *implementation.get(size, ["logic developer", "interface designer", "HTTP integrator"]),
             *specialists, "independent reviewer"]
    return dict(strategy, runtime=runtime, roles=roles, rationale=reason,
                max_candidates=count, max_tasks_per_arm=size, specialists=specialists,
                calls_required=5 + count * (size + 1))


def specialist_tasks(strategy, brief, *, arm="A"):
    """Build a task DAG using scoped file ownership and dependency-ordered edits."""
    if strategy["route"] != "web":
        return []
    count = strategy["max_tasks_per_arm"]
    specialists = strategy["specialists"]
    runtime = strategy["runtime"]
    logic, app = ("logic.js", "app.js") if runtime == "node" else ("logic.py", "app.py")
    integration = {
        "node": "Use built-in Node.js modules only. Export solve via module.exports = {solve} in logic.js. "
                "In app.js require('./logic') and use node:http. Use CommonJS throughout.",
        "python": "Use the Python standard library. In app.py import solve from logic.py.",
        "flask": "In app.py use Flask, import solve from logic.py and disable debug and reload.",
    }[runtime]
    common = (f"Candidate {arm}. {brief}\n{integration}\nDesign for {strategy['audience']}. "
              f"Measure success using {strategy['success_metric']}.")
    if strategy["constraints"]:
        common += " Respect these constraints. " + " | ".join(strategy["constraints"])
    logic_work = "Implement solve with a deterministic result and explicit invalid-input handling."
    if "numerical analyst" in specialists:
        logic_work += " Preserve units and precision. Define rounding only at display time."
    if "data engineer" in specialists:
        logic_work += " Check row structure, missing values and duplicates without silently losing input."
    ui_work = "Create a self-contained index.html with labelled inputs, visible results and recoverable errors."
    http_work = "Connect the public endpoints to solve, serve index.html and implement GET /healthz."
    access = "Verify keyboard order, focus, readable contrast, screen reader status messages and error labels."
    privacy = "Review request handling for unnecessary data retention. Keep raw inputs out of logs and error details."
    extra_access = count >= 4 and "accessibility specialist" in specialists
    extra_privacy = count >= 4 + int(extra_access) and "privacy reviewer" in specialists
    if "accessibility specialist" in specialists and not extra_access:
        ui_work += " " + access
    if "privacy reviewer" in specialists and not extra_privacy:
        http_work += " " + privacy

    def task(name, owns, dependencies, instructions):
        return {"id": name, "owns": owns, "depends_on": dependencies,
                "brief": f"{common}\n{instructions} Return only your owned files."}

    if count == 1:
        return [task("fullstack", [logic, "index.html", app], [], " ".join((logic_work, ui_work, http_work)))]
    ui = task("ui", ["index.html"], [], ui_work)
    if count == 2:
        return [task("backend", [logic, app], [], logic_work + " " + http_work), ui]
    tasks = [task("logic", [logic], [], logic_work), ui]
    if extra_access:
        tasks.append(task("accessibility", ["index.html"], ["ui"], access))
    tasks.append(task("server", [app], ["logic", "accessibility" if extra_access else "ui"], http_work))
    if extra_privacy:
        tasks.append(task("privacy", [app], ["server"], privacy))
    return tasks


# A procedure is a proposal for a field test. Evidence selects a checkpoint,
# never an arbitrary instruction or a participant's words for republication.
_CHECKPOINTS = (
    (r"\b(?:missing|late|waiting|unanswered|incomplete|delay|overdue)\b",
     "Collect missing inputs",
     "List each expected response and a due time. Mark each as received, pending or unavailable. "
     "After the deadline, ask once for outstanding items and record any unresolved gap.",
     "Every expected response has a status."),
    (r"\b(?:duplicate[s]?|repeated|twice|double[- ]count|double[- ]booked)\b",
     "Remove duplicate entries",
     "Assign one reference to each item. Group repeated references, compare their values and "
     "count each confirmed item once. Flag conflicting versions for review.",
     "No item is counted twice."),
    (r"\b(?:handoff|hand[- ]?over|owner|responsibility|shift|volunteer[s]?|unassigned)\b",
     "Hand over explicitly",
     "Write down the pending item, the next action, the receiver and its due time. "
     "Ask the receiver to repeat the next action before the outgoing person signs off.",
     "Every pending item has an acknowledged owner and deadline."),
    (r"\b(?:confusing|unclear|ambiguous|misread|instructions|inconsistent|format)\b",
     "Standardize the request",
     "Use the same short prompt for everyone. Ask one person to restate it in their own words. "
     "Resolve conflicting interpretations before distributing it.",
     "The recipient can restate the request unaided."),
    (r"\b(?:availability|scheduling|meeting|slots?|replies)\b",
     "Check a shared time",
     "Draw one row per person and one column per agreed time label. Mark affirmative replies. "
     "Report a shared time only if every row agrees. Otherwise record that no time is confirmed.",
     "A second reader checked that every person agreed to the reported time."),
    (r"\b(?:lost|inventory|supplies|stock|equipment|borrowed|returned)\b",
     "Reconcile the list",
     "Count the items present and compare that tally with the expected list. "
     "Note the last confirmed location and next check for each discrepancy.",
     "Each discrepancy has a recorded follow-up."),
)


def _inline(value):
    """Keep owner-supplied labels in a single literal Markdown line."""
    return re.sub(r"([\\\x60*_<>\[\]#!|])", r"\\\1", " ".join(value.split()))


def process_deliverable(brief, report):
    """Create an owner-facing procedure from current evidence, without an agent call."""
    strategy = select_strategy(brief, report)
    if strategy["route"] != "process":
        raise ValueError("A workflow guide requires a process brief")
    evidence = [item for item in report.get("evidence", []) if item.get("status") == "available"]
    checkpoints = []
    for pattern, name, action, done in _CHECKPOINTS:
        references = [item["id"] for item in evidence if re.search(pattern, item["text"], re.I)]
        if references:
            checkpoints.append({"name": name, "action": action, "done": done, "sources": references})
    if not checkpoints:
        checkpoints.append({
            "name": "Locate the bottleneck",
            "action": "Walk through a recent example. Record each step, who performs it and where "
                      "it stops. Choose one repeated delay and remove or simplify that step for the next run.",
            "done": "The current method and the single proposed change are documented.",
            "sources": [],
        })
    steps = [
        "Choose two comparable examples. Run the first with the usual method. Record time, mistakes and help.",
        *(item["action"] for item in checkpoints),
        "Try the second example using this checklist. Record the same measures and any new failure. "
        "Keep the original procedure if the result worsens or the evidence is incomplete.",
    ]
    checklist = ["The comparison uses similar tasks.", *(item["done"] for item in checkpoints),
                 "The owner reviewed the result against the agreed measure."]
    heading = "Workflow trial guide"
    template = "Item ____  Owner ____  Due ____  Status ____  Next action ____  Confirmed by ____"
    lines = [f"# {heading}", "", f"**Goal**  {_inline(strategy['objective'])}", "",
             f"**For**  {_inline(strategy['audience'])}", "",
             f"**Success measure**  {_inline(strategy['success_metric'])}", ""]
    if strategy["constraints"]:
        lines += ["## Requirements", *("- " + _inline(c) for c in strategy["constraints"]), ""]
    lines += ["## Procedure", *(f"{i}. {step}" for i, step in enumerate(steps, 1)), "",
              "## Checklist", *("- [ ] " + item for item in checklist), "",
              "## Working record", "    " + template, "",
              "| Method | Time | Mistakes | Help | Result |", "| --- | --- | --- | --- | --- |",
              "| Current | | | | |", "| Proposed | | | | |", "",
              "This procedure is a proposal. Its effect has not yet been measured."]
    return {"title": heading, "steps": steps, "checklist": checklist, "template": template,
            "outcome": strategy["success_metric"], "checkpoints": checkpoints,
            "evidence_ids": [item["id"] for item in evidence], "evidence_digest": report.get("digest"),
            "status": "proposed" if evidence else "needs_evidence", "markdown": "\n".join(lines)}
