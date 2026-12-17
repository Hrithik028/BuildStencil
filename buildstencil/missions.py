"""Validated mission intake, feedback and manual comparison inputs."""

import json
from dataclasses import asdict

from buildstencil.outcomes import Policy, Trial, compare


DEFAULT_LIMITS = {
    "timebox_hours": 168, "cadence_hours": 24, "max_iterations": 5,
    "max_candidates_per_experiment": 2, "max_agent_calls": 60, "max_parallel_agents": 2,
}


def text_field(value: object, name: str, limit: int = 4096) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Provide a non-empty {name} of at most {limit} characters")
    return value


def intake(body: dict) -> dict:
    if not isinstance(body, dict):
        raise ValueError("Supply a mission object")
    allowed = {"request_id", "problem", "constraints", "research_mode", "profile", "public_query", *DEFAULT_LIMITS}
    profile = body.get("profile", "research")
    if profile not in ("research", "study", "cook", "codex", "adaptive", "discovery", "studio"):
        raise ValueError("Unknown mission profile")
    if profile in ("discovery", "adaptive", "studio"):
        allowed.update(("documents", "public_sources", "auto_recover"))
    if profile == "discovery":
        allowed.update(("objective", "success_metric", "audience", "evidence", "budget", "audit"))
    if profile == "studio":
        allowed.update(("objective", "success_metric", "audience", "evidence", "budget", "skills",
                        "runtime", "kind", "contract", "seed", "repair_limit", "learn_from", "examples",
                        "delegate", "challenge", "auto_challenge"))
    if profile == "adaptive":
        allowed.update(("objective", "success_metric", "audience", "deliverable", "runtime",
                        "skills", "evidence", "budget", "benchmark"))
    public = body.get("research_mode") == "provided_and_public"
    if body.keys() - allowed or (not public and body.get("research_mode", "provided_only") != "provided_only"):
        raise ValueError("Unknown intake option or unsupported research mode")
    if "public_query" in body and not public:
        raise ValueError("Public search needs explicit opt-in")
    constraints = body.get("constraints", [])
    if not isinstance(constraints, list):
        raise ValueError("Supply constraints as a list")
    budget = body.get("budget", {})
    if not isinstance(budget, dict) or budget.keys() - DEFAULT_LIMITS.keys():
        raise ValueError("Budget must contain only supported mission limits")
    if budget.keys() & body.keys():
        raise ValueError("Specify each limit once, either in budget or at the top level")
    limits = {key: body.get(key, budget.get(key, default)) for key, default in DEFAULT_LIMITS.items()}
    if any(type(v) is not int or not 1 <= v <= 1_000_000 for v in limits.values()):
        raise ValueError("Mission limits must be positive integers up to 1000000")
    brief = {
        "problem": text_field(body.get("problem"), "problem"),
        "constraints": [text_field(c, "constraint") for c in constraints],
        "research_mode": body.get("research_mode", "provided_only"), "limits": limits,
        "profile": profile,
        "public_query": text_field(body.get("public_query"), "public_query", 160)
                        if public and ("public_query" in body or not body.get("public_sources")) else None,
    }
    if profile in ("discovery", "adaptive", "studio"):
        from buildstencil.library import validate_sources
        brief.update(validate_sources(body, public))
        if type(body.get("auto_recover", False)) is not bool:
            raise ValueError("auto_recover must be boolean")
        if body.get("auto_recover"):
            brief["auto_recover"] = True
    if profile == "discovery":
        if type(body.get("audit", False)) is not bool:
            raise ValueError("audit must be boolean")
        brief["audit"] = body.get("audit", False)
    if profile == "studio":
        from buildstencil.studio import settings
        brief.update(settings(body))
        if type(body.get("auto_challenge", False)) is not bool:
            raise ValueError("auto_challenge must be boolean")
        if body.get("auto_challenge"):
            if "challenge" in body:
                raise ValueError("Choose automatic or supplied challenge")
            brief["auto_challenge"] = True
        if "challenge" in body:
            from buildstencil.agents import AgentError
            from buildstencil.projects import validate_checks
            try:
                brief["challenge"] = validate_checks(body["challenge"])
            except AgentError as exc:
                raise ValueError("Invalid independent challenge") from exc
        if type(body.get("delegate", False)) is not bool:
            raise ValueError("delegate must be boolean")
        if body.get("delegate"):
            if not brief["repair_limit"]:
                raise ValueError("Delegation requires a retry allowance")
            brief["delegate"] = True
    if profile == "adaptive":
        from buildstencil.experiments import validate_benchmark
        brief["benchmark"] = validate_benchmark(body.get("benchmark"))
        for key, options in (("deliverable", ("auto", "investigation", "process", "web")),
                             ("runtime", ("auto", "python", "node", "flask"))):
            choice = body.get(key, "auto")
            if choice not in options:
                raise ValueError(f"Choose {key} from {', '.join(options)}")
            brief[key] = choice
    if profile in ("discovery", "adaptive", "studio"):
        brief["objective"] = text_field(body.get("objective", brief["problem"]), "objective")
        for key in ("audience", "success_metric"):
            brief[key] = text_field(body[key], key, 1024) if key in body else ""
        for key in (("evidence",) if profile == "discovery" else ("skills", "evidence")):
            values = body.get(key, [])
            if not isinstance(values, list) or len(values) > 16:
                raise ValueError(f"Provide a list of at most 16 {key} entries")
            size = 100 if key == "skills" else 2000
            brief[key] = [text_field(value, key, size).strip() for value in values]
    return brief


def validate_feedback(body: dict) -> None:
    if body.keys() - {"request_id", "expected_revision", "source", "text", "candidate", "decision"}:
        raise ValueError("Unexpected feedback fields")
    text_field(body.get("source"), "source", 200)
    text_field(body.get("text"), "feedback")
    if "candidate" in body:
        text_field(body["candidate"], "candidate", 128)
    if "decision" in body and (body["decision"] != "test_partial_attendance"
                               or body.get("candidate") != "V1"):
        raise ValueError("Unsupported pilot decision")


def evaluate_snapshot(snapshot: dict) -> dict:
    """Replay an M1 simulation. Client claims are never evidence of live verification."""
    fields = {"policy", "hypotheses", "trials", "simulated_verified"}
    if not isinstance(snapshot, dict) or snapshot.keys() != fields:
        raise ValueError("Provide policy, hypotheses, trials and simulated_verified")
    try:
        policy = Policy(**snapshot["policy"])
        trials = [Trial(**row) for row in snapshot["trials"]]
    except TypeError as error:
        raise ValueError("Invalid comparison policy or trial fields") from error
    if policy.source != "synthetic" or not isinstance(snapshot["trials"], list):
        raise ValueError("Only synthetic trial lists are accepted for manual comparisons")
    hypotheses = snapshot["hypotheses"]
    verified = snapshot["simulated_verified"]
    if (not isinstance(hypotheses, dict) or not isinstance(policy.methods, dict)
            or hypotheses.keys() != policy.methods.keys()
            or not isinstance(verified, dict) or verified.keys() - policy.methods.keys()):
        raise ValueError("Hypotheses and simulated verification must match the planned methods")
    for prediction in hypotheses.values():
        text_field(prediction, "hypothesis")
    for ref in verified.values():
        text_field(ref, "simulated version")
    result = compare(policy, trials, verified=verified)
    # Keep replay output identical to the JSON stored in the event log.
    return json.loads(json.dumps(asdict(result), allow_nan=False))
