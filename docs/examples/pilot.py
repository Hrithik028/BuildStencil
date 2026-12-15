"""Exercise the entire offline build and replay path using Git, Docker and Chrome."""
import json
from pathlib import Path
from uuid import uuid4

from buildstencil.coordinator import Coordinator
from buildstencil.mission_store import MissionStore
from buildstencil.pilots import STUDY
from buildstencil.scheduler import Scheduler
from buildstencil.trials import TrialStore
from docs.examples.mission import snapshot


def simulated_trial(store, mid, releases):
    ledger = TrialStore(store, releases.digest)
    case = snapshot("base")
    policy = case["policy"]
    exp = policy["protocol_id"]
    def request(key):
        return {"request_id": key, "expected_revision": store.get(mid)["revision"]}
    ledger.freeze(mid, {**request("freeze"), "policy": policy,
                        "control_instructions": "Inspect complete chat replies unaided."})
    allocation = ledger.lock(mid, exp, {
        **request("lock"), "participants": [f"synthetic-{i}" for i in range(len(case["trials"]))],
    })
    for participant, slot in allocation["allocation"].items():
        row = next(row for row in case["trials"] if row["case_id"] == slot["case_id"]
                   and row["method"] == slot["method"])
        trial = dict(row, participant_ref=participant, artifact_ref=allocation["bindings"][row["method"]])
        ledger.record(mid, exp, {**request(participant), "trial": trial})
    result = ledger.results(mid, exp)
    assert result["winner"] == "A" and result["promotion"] is None
    return result


def run(profile, output):
    output.mkdir(exist_ok=True, parents=True)
    path = output / "missions.db"
    store = MissionStore(path)
    problem = (STUDY["mission"]["problem"] if profile == "study"
               else "Help home cooks resize a recipe without losing fractional amounts.")
    mid = store.create({"request_id": uuid4().hex, "problem": problem, "profile": profile})["id"]
    print("Mission", mid, profile, flush=True)
    scheduler = Scheduler(store)
    scheduler.action(mid, {"action": "schedule", "request_id": "start", "expected_revision": 1})
    coordinator = Coordinator(store)
    for stage in range(2 if profile == "study" else 1):
        if stage:
            store = MissionStore(path)
            scheduler = Scheduler(store)
            coordinator = Coordinator(store)
            for note in STUDY["iterations"][1]["feedback"]:
                store.record(mid, "feedback", {
                    "request_id": note["id"], "expected_revision": store.get(mid)["revision"],
                    "text": note["text"], "candidate": "V1",
                    "source": note["type"],
                    **({"decision": "test_partial_attendance"} if note["id"] == "F2" else {}),
                })
        checkpoint = scheduler.tick(coordinator)
        if not checkpoint or not checkpoint.get("details", {}).get("builds"):
            raise RuntimeError(checkpoint)
        for version, build in checkpoint["details"]["builds"].items():
            if build["status"] != "verified":
                raise RuntimeError(build)
            archive, evidence = coordinator.releases.get(mid, version)
            (output / (version + ".zip")).write_bytes(archive)
            (output / (version + ".json")).write_text(json.dumps(evidence, indent=2), encoding="utf8")
            print(version, build["status"], evidence["digest"], flush=True)
    if profile == "study":
        result = simulated_trial(store, mid, coordinator.releases)
        print("Synthetic trial", result["winner"], "promotion", result["promotion"], flush=True)
    (output / (profile + ".json")).write_text(json.dumps(store.timeline(mid), indent=2), encoding="utf8")
    return mid


if __name__ == "__main__":
    output = Path("artifacts/pilot").resolve()
    for profile in ("study", "cook"):
        run(profile, output)
