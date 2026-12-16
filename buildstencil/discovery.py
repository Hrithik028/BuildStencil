"""Plan an investigation without authorizing a build or changing the mission."""

from buildstencil.agents import AgentError, validate_response
from buildstencil.research import _corpus, digest


def _validate(plan, passages):
    validate_response("discovery", plan)
    if not plan["questions"] or not plan["assumptions"]:
        raise AgentError("Missing questions or assumptions")
    cited = set()
    for observation in plan["observations"]:
        source, quote = observation["source_id"], observation["quote"]
        if source not in passages or quote not in passages[source]:
            raise AgentError("Unknown or inaccurate discovery quote")
        cited.add(source)
    if "problem" not in cited:
        raise AgentError("Missing citation to the original problem")
    for left, right, field in (("cause_a", "cause_b", "possible_cause"),
                               ("manual", "alternative", "intervention")):
        a, b = (" ".join(plan[key][field].casefold().split()) for key in (left, right))
        if a == b:
            raise AgentError("Expected two distinct proposals")


def discover(brief, sources, agent, previous, now):
    """Keep the proposal private. An owner can inspect each revision in the timeline."""
    notes = [{"id": f"supplied-{n}", "kind": "provided", "text": text}
             for n, text in enumerate(brief["evidence"])]
    evidence = _corpus([{"id": "problem", "kind": "request", "text": brief["problem"]},
                        *notes, *sources], now, 64)
    passages = {r["id"]: r["text"] for r in evidence if r["status"] == "available"}
    owner = {key: brief[key] for key in ("problem", "objective", "audience",
                                         "success_metric", "constraints")}
    context = {"owner": owner, "passages": passages,
               "sources": {r["id"]: [r["kind"], r["locator"]] for r in evidence if r["id"] in passages}}
    key = digest(context)
    reuse = previous.get("input_digest") == key and "proposal" in previous
    proposal = previous["proposal"] if reuse else agent("discovery", context)
    _validate(proposal, passages)
    audit = None
    if brief.get("audit"):
        audit = previous.get("audit") if reuse else None
        if not audit:
            audit = agent("evidence_reviewer", {**context, "proposal": proposal})
        validate_response("evidence_reviewer", audit)
        refs = audit["sources"]
        if {r["source_id"] for r in refs} != set(passages):
            raise AgentError("Each passage needs a source assessment")
        if any(r["quote"] not in passages[r["source_id"]] for r in refs):
            raise AgentError("Audit quote does not occur in the source")
        if len({c["scenario"].casefold().strip() for c in audit["checks"]}) < 2 or not audit["next_questions"]:
            raise AgentError("Audit requires two different scenarios and a follow-up question")

    # An unavailable source cannot support an implementation decision, even on cache hits.
    missing = [r["id"] for r in evidence if r["status"] in ("failed", "expired")]
    route = proposal["route"]
    if (missing or (audit and not audit["proceed"])) and route in ("web", "process"):
        route = "investigation"
    plan = {**proposal, "owner": owner, "route": route, "unavailable": missing,
            "input_digest": key, "execution": "plan_only"}
    if route != proposal["route"]:
        plan["rationale"] = "Resolve missing evidence or review objections before acting."
        plan["next_step"] = "Recheck unavailable sources and the reviewer's questions."
    if audit:
        plan["audit"] = audit
    report = {"decision": "discovery", "input_digest": key, "evidence": evidence,
              "proposal": proposal, "digest": digest(plan),
              "gaps": plan["questions"] + (audit["next_questions"] if audit else []),
              "audit": audit, "calls": int(not reuse) + int(bool(audit) and not reuse)}
    return {"discovery": plan, "research": report, "strategy": {"route": route, "runtime": None},
            "progress": previous.get("digest") != report["digest"],
            "waiting": not (brief["public_query"] or brief.get("public_sources")), "next_action": plan["next_step"]}
