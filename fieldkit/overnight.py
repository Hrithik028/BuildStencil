"""Two-process wall-clock acceptance probe for BuildStencil's local scheduler.

Run prepare once with a fresh state folder, then verify from a different Python
process the next morning. The gap must be at least eight hours and cross midnight
in the starting machine's local time. This script installs no automation. It
does not call models, bind ports, read user missions, or change project files.
It uses a dedicated test mission, a real SQLite database and synchronous ticks.
"""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from uuid import uuid4


MIN_GAP = timedelta(hours=8)
PROCESS_NONCE = uuid4().hex
DATABASE = "overnight.sqlite3"


class ProbeError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ProbeError(message)


def project_signature(project):
    # Pin both scheduler and mission schema across the two process launches.
    files = ("scheduler.py", "mission_store.py", "missions.py", "outcomes.py")
    signature = {}
    for name in files:
        path = project / "buildstencil" / name
        require(path.is_file(), f"Missing project file: {path}")
        signature[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return signature


def load_project(project):
    signature = project_signature(project)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(project))
    from buildstencil.mission_store import MissionStore
    from buildstencil.scheduler import Scheduler

    for cls in (MissionStore, Scheduler):
        module = Path(sys.modules[cls.__module__].__file__).resolve()
        require(module.parent == project / "buildstencil", "Imported a different BuildStencil package")
    return signature, MissionStore, Scheduler


def write_once(path, record):
    with path.open("x", encoding="utf-8") as output:
        json.dump(record, output, indent=2, sort_keys=True)
        output.write("\n")


def read_manifest(state):
    manifest = json.loads((state / "prepared.json").read_text(encoding="utf-8"))
    require(manifest.get("format") == 1, "Unknown probe format")
    require((state / DATABASE).is_file(), "Missing probe database")
    require(not (state / "verified.json").exists(), "This probe already completed")
    require(not (state / "verification-started.json").exists(),
            "Verification in progress or interrupted. Inspect the state before using a fresh folder.")
    return manifest


def check_elapsed(manifest, now):
    require(manifest["pid"] != os.getpid() and manifest["process"] != PROCESS_NONCE,
            "Verification requires a new Python process")
    prepared = datetime.fromisoformat(manifest["prepared_at"])
    require(prepared.tzinfo is not None and now.tzinfo is not None, "Use timezone-aware timestamps")
    elapsed = now.astimezone(timezone.utc) - prepared.astimezone(timezone.utc)
    require(elapsed >= MIN_GAP, "Too early. Wait at least eight elapsed hours after prepare.")
    # Compare dates at the original UTC offset so a timezone setting change
    # alone cannot manufacture a midnight crossing.
    require(now.astimezone(prepared.tzinfo).date() > prepared.date(),
            "Too early. Wait until after local midnight.")
    require(now.timestamp() < manifest["deadline"], "Probe deadline expired. Start a fresh probe.")
    require(now.timestamp() >= manifest["next_at"], "Scheduled checkpoint is not due yet")
    return elapsed.total_seconds()


def run_checkpoint(scheduler, mid, phase):
    tokens = []

    def handler(lease):
        require(lease.mid == mid, "Unexpected mission")
        lease.check()
        tokens.append(lease.token)
        return {"progress": True, "next_action": "overnight probe", "probe_phase": phase}

    result = scheduler.tick(handler)
    require(result and result.get("details", {}).get("probe_phase") == phase,
            f"Scheduler failed to persist {phase} checkpoint")
    require(scheduler.tick(handler) is None, "Duplicate immediate dispatch")
    require(len(tokens) == 1, "Expected exactly one handler invocation")
    return tokens[0]


def inspect_state(store, scheduler, mid, phases):
    status = scheduler.status(mid)
    mission = store.get(mid)
    events = store.timeline(mid)["events"]
    require([e["operation"] for e in events] == ["create", "action"] + ["checkpoint"] * len(phases),
            "Unexpected mission history")
    require([e["response"]["details"]["probe_phase"] for e in events[2:]] == phases,
            "Unexpected checkpoint sequence")
    require(mission["iterations"] == len(phases), "Unexpected iteration count")
    require(mission["revision"] == len(events), "Unexpected revision count")
    require(status["scheduled"] and not status["active"] and status["status"] == "active",
            "Scheduler is not idle and ready")
    require(status["calls"] == 0 and mission["recommendation"] is None,
            "Unexpected agent spend or promotion")
    require(status["next_at"] is not None, "No recorded next wake")
    return {"iterations": mission["iterations"], "revision": mission["revision"],
            "next_at": status["next_at"], "deadline": mission["deadline"],
            "calls": status["calls"], "checkpoint_times": [e["recorded_at"] for e in events[2:]]}


def prepare(state, signature, store_type, scheduler_type):
    # Never mix acceptance probes with an existing database.
    state.mkdir(parents=True, exist_ok=False)
    store = store_type(state / DATABASE)
    scheduler = scheduler_type(store)
    try:
        created = store.create({
            "request_id": "probe-create", "problem": "Test restart after elapsed overnight downtime",
            "cadence_hours": 1, "timebox_hours": 72, "max_iterations": 4,
        })
        mid = created["id"]
        scheduler.action(mid, {"request_id": "probe-enroll", "action": "schedule",
                               "expected_revision": created["revision"], "reason": "Local probe only"})
        token = run_checkpoint(scheduler, mid, "before")
        info = inspect_state(store, scheduler, mid, ["before"])
    finally:
        scheduler.close()
    prepared = datetime.now().astimezone()
    record = {
        "format": 1, "mission": mid, "signature": signature, "pid": os.getpid(),
        "process": PROCESS_NONCE, "prepared_at": prepared.isoformat(),
        "earliest_verify": max(prepared + MIN_GAP,
                               (prepared + timedelta(days=1)).replace(hour=0, minute=0, second=0,
                                                                     microsecond=0)).isoformat(),
        "first_lease": token, **info,
    }
    write_once(state / "prepared.json", record)
    return {"status": "pending", "state": str(state), "earliest_verify": record["earliest_verify"],
            "deadline": datetime.fromtimestamp(info["deadline"], timezone.utc).isoformat()}


def verify(state, signature, store_type, scheduler_type):
    manifest = read_manifest(state)
    require(signature == manifest["signature"], "Project changed between launches. Use a fresh probe.")
    now = datetime.now().astimezone()
    elapsed = check_elapsed(manifest, now)
    write_once(state / "verification-started.json", {"pid": os.getpid(), "timestamp": now.isoformat()})
    mid = manifest["mission"]
    store = store_type(state / DATABASE)
    scheduler = scheduler_type(store)
    try:
        before = inspect_state(store, scheduler, mid, ["before"])
        require(all(manifest[key] == value for key, value in before.items()),
                "Saved state changed during downtime")
        token = run_checkpoint(scheduler, mid, "after")
        require(token != manifest["first_lease"], "Stale worker lease was reused")
        after = inspect_state(store, scheduler, mid, ["before", "after"])
        require(after["next_at"] > now.timestamp(), "Missed ticks were not coalesced")
    finally:
        scheduler.close()
    record = {
        "status": "passed", "scope": "local SQLite scheduler downtime and coalesced restart",
        "mission": mid, "signature": signature, "prepared_at": manifest["prepared_at"],
        "verified_at": now.isoformat(), "elapsed_seconds": elapsed,
        "first_pid": manifest["pid"], "second_pid": os.getpid(), **after,
    }
    write_once(state / "verified.json", record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["prepare", "verify"])
    parser.add_argument("--project", type=Path, required=True, help="Trusted BuildStencil checkout")
    parser.add_argument("--state", type=Path, required=True, help="Dedicated state directory, new on prepare")
    args = parser.parse_args()
    try:
        project = args.project.resolve(strict=True)
        state = args.state.resolve()
        phase = prepare if args.phase == "prepare" else verify
        print(json.dumps(phase(state, *load_project(project)), indent=2))
    except (OSError, ValueError, ImportError, KeyError, ProbeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
