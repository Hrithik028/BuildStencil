"""Check a normalized brief against current local capacity before live dispatch."""
import argparse
import json
import os
from pathlib import Path
import shutil

from buildstencil.containers import ensure_runtime
from buildstencil.missions import intake
from buildstencil.strategy import select_strategy
from buildstencil.studio import strategy_for


def inspect(brief, root, *, remaining=None, disk=None, reserve=2, seconds=None, offline=False):
    studio = brief["profile"] == "studio"
    plan = (strategy_for if studio else select_strategy)(brief)
    public = bool(brief.get("public_query") or brief.get("public_sources"))
    free = shutil.disk_usage(root).free
    available = brief["limits"]["max_agent_calls"] if remaining is None else remaining
    count = plan["max_candidates"]
    required = plan["calls_required"]
    needs = 2_000_000 * count
    reasons = []
    if seconds is not None and seconds <= 0:
        reasons.append("deadline")
    if public and (offline or brief["research_mode"] != "provided_and_public"):
        reasons.append("offline_research")
    if any(s["provider"] == "web" for s in brief.get("public_sources", [])) and not os.getenv("BUILDSTENCIL_BRAVE_KEY"):
        reasons.append("search_credentials")
    if plan["route"] == "unsupported":
        reasons.append("unsupported_target")
    if plan["route"] == "investigation" and (studio or "Insufficient calls" in plan["rationale"]):
        reasons.append("call_budget")
    if count:
        required += max(0, reserve - count) if studio else max(0, reserve - count - 1)
        if required > available:
            reasons.append("call_budget")
        if free < needs or (disk is not None and disk < needs):
            reasons.append("disk_budget")
        if not shutil.which("git"):
            reasons.append("git")
        if not shutil.which("codex"):
            reasons.append("agent_runtime")
        if not reasons:
            try:
                ensure_runtime(plan["runtime"])
            except (OSError, RuntimeError, ValueError):
                reasons.append("container_runtime")
    return dict(ready=not reasons, blocked=reasons, route=plan["route"], runtime=plan["runtime"],
                required_calls=required, remaining_calls=available, review_reserve=reserve,
                required_bytes=needs, free_bytes=free, public_research=public,
                alternative="Investigate supplied evidence offline" if reasons else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    brief = intake(json.loads(args.brief.read_text(encoding="utf-8-sig")))
    if brief["profile"] not in ("adaptive", "studio"):
        parser.error("Expected adaptive or studio brief")
    result = inspect(brief, Path.cwd(), offline=args.offline)
    print(json.dumps(result))
    raise SystemExit(int(not result["ready"]))
