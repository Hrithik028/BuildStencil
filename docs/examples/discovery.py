"""Run a private discovery mission with an optional independent evidence review."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from buildstencil.coordinator import Coordinator
from buildstencil.experiments import latest_output
from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler


def run(problem, folder, *, audit=False):
    store = MissionStore(folder / "missions.db")
    mission = store.create(dict(request_id="start", problem=problem, profile="discovery",
                                audit=audit, max_agent_calls=2 if audit else 1, max_iterations=1))
    mid = mission["id"]
    scheduler = Scheduler(store)
    try:
        scheduler.action(mid, dict(request_id="go", expected_revision=1, action="schedule"))
        result = scheduler.tick(Coordinator(store))
        if "details" not in result:
            raise RuntimeError(result.get("error", "Discovery interrupted"))
    finally:
        scheduler.close()
    return latest_output(MissionStore(store.path), mid, "discovery")["discovery"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("problem")
    parser.add_argument("--live", action="store_true", required=True,
                        help="Send this brief to the signed-in Codex planner")
    parser.add_argument("--audit", action="store_true", help="Use one more session for independent review")
    args = parser.parse_args()
    path = Path("artifacts/discovery") / uuid4().hex
    print("Private mission directory", path, flush=True)
    print(json.dumps(run(args.problem, path, audit=args.audit), indent=2))
