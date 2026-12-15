"""Run a local M1 mission with a real SQLite history and synthetic observations."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from buildstencil.mission_store import MissionStore
from buildstencil.missions import evaluate_snapshot


example = json.loads(Path(__file__).with_name("study-group.json").read_text(encoding="utf-8"))


def snapshot(name: str) -> dict:
    plan = example["comparison"]
    rule = example["outcome"]
    scenario = next(item for item in plan["rehearsals"] if item["case"] == name)
    arms = [item for item in plan["hypotheses"] if item["arm"] is not None]
    versions = {item["arm"]: item.get("candidate", "chat-v1") for item in arms}
    answers = {case["id"]: case["common"] or ["none"] for case in plan["cases"]}
    policy = {
        "protocol_id": plan["protocol"], "source": "synthetic", "control": plan["control"],
        "methods": versions, "answers": answers, "required_successes": rule["required_successes"],
        "seconds_per_success": rule["seconds_per_success"], "minimum_gain": plan["minimum_gain_in_successes"],
    }
    trials = []
    durations = plan["synthetic_scores_in_case_order"] | scenario.get("replace_seconds", {})
    for method, times in durations.items():
        for i, seconds in enumerate(times):
            case = plan["cases"][i]["id"]
            violation = bool(scenario.get("false_unanimity", {}).get(method)) and case == "none"
            trials.append({
                "trial_id": f"{name}-{method}-{case}", "participant_ref": f"demo-{name}-{method}-{i}",
                "protocol_id": policy["protocol_id"], "method": method, "artifact_ref": versions[method],
                "case_id": case, "elapsed_seconds": seconds, "answer": "mon" if violation else answers[case][0],
                "assisted": False, "violation": violation, "status": "answered",
                "source": "synthetic", "observed_at": None,
            })
    return {
        "policy": policy, "trials": trials,
        "hypotheses": {item["arm"]: item["prediction"] for item in arms},
        "simulated_verified": {k: v for k, v in versions.items() if k not in scenario.get("unverified", [])},
    }


def main():
    with TemporaryDirectory(prefix="stencil-demo-") as folder:
        path = Path(folder) / "missions.db"
        store = MissionStore(path)
        created = store.create({"request_id": "demo", **example["mission"]})
        mid = created["id"]
        print("Synthetic mission in a temporary database:", created["problem"])
        store.record(mid, "feedback", {
            "request_id": "note", "expected_revision": 1,
            "source": "synthetic", "text": "Compare complete replies only.",
        })
        for revision, name in enumerate(("base", "reverse", "missing"), start=2):
            body = {"request_id": name, "expected_revision": revision, "snapshot": snapshot(name)}
            result = store.record(mid, "advance", body)
            store = MissionStore(path)
            if store.record(mid, "advance", body) != result:
                raise RuntimeError("Request retry changed the saved result")
        for event in store.timeline(mid)["events"]:
            if event["operation"] == "advance":
                decision = evaluate_snapshot(event["input"]["snapshot"])
                if decision != event["response"]["result"]:
                    raise RuntimeError("Replay disagrees with the saved decision")
                print("Replayed", event["input"]["request_id"], "=>", decision["winner"] or decision["decision"])
        state = store.get(mid)
        print("Saved iterations:", state["iterations"], "| Live recommendation:", state["recommendation"])


if __name__ == "__main__":
    main()
