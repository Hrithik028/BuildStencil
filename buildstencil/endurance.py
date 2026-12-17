"""Seven-day, zero-model scheduler endurance trial in a dedicated directory."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import time

from buildstencil.coordinator import Coordinator
from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler

STEP = 21600
SLOTS = 29


def sample(folder, clock=time.time):
    store = MissionStore(folder / "endurance.db", clock=clock)
    scheduler = Scheduler(store)
    try:
        mission = store.create(dict(profile="adaptive", request_id="week", deliverable="process",
                                    problem="Prevent missing items during a library shift handover.",
                                    timebox_hours=192, max_iterations=32))
        mid = mission["id"]
        started = mission["deadline"] - 192 * 3600
        if not scheduler.status(mid)["scheduled"]:
            scheduler.action(mid, dict(request_id="go", expected_revision=1, action="schedule"))
        now = clock()
        slot = min(SLOTS - 1, int((now - started) // STEP))
        with closing(store.connect()) as db:
            last = db.execute("SELECT request_id FROM mission_events WHERE mission_id=? AND operation='feedback' "
                              "ORDER BY revision DESC LIMIT 1", (mid,)).fetchone()
        token = f"sample-{slot}"
        if (not last or last[0] != token) and now < mission["deadline"]:
            store.record(mid, "feedback", dict(
                request_id=token, expected_revision=store.get(mid)["revision"], source="synthetic",
                text=f"Simulated shift {slot}. Check for missing handover items and owner sign-off."))
        scheduler.tick(Coordinator(store))
        with closing(store.connect()) as db:
            checks = [r[0] for r in db.execute(
                """SELECT recorded_at FROM mission_events WHERE mission_id=? AND operation='checkpoint'
                   AND json_extract(response,'$.details.deliverable.markdown') IS NOT NULL ORDER BY revision""",
                (mid,))]
        calls = scheduler.status(mid)["calls"]
        gaps = [b - a for a,b in zip([started] + checks, checks + [now])]
        covered = {int((at - started) // STEP) for at in checks}
        valid = (len(checks) == SLOTS and covered == set(range(SLOTS))
                 and max(gaps) <= STEP + 600 and not calls)
        done = slot >= SLOTS - 1
        missed = sorted(set(range(slot)) - covered)
        result = dict(status=("passed" if valid else "incomplete") if done else "running",
                      missed_slots=missed, coverage_intact=not missed and max(gaps) <= STEP + 600,
                      started=started, due=started + STEP*(SLOTS - 1), sampled=now,
                      calls=calls, checkpoints=len(checks), expected=SLOTS, max_gap_seconds=max(gaps),
                      scope="Synthetic process mission, scheduler reopened every six hours")
        tmp = folder / "progress.tmp"
        tmp.write_text(json.dumps(result, indent=2), encoding="utf8")
        tmp.replace(folder / "progress.json")
        return result
    finally:
        scheduler.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    while True:
        status = sample(args.folder)
        print(json.dumps(status), flush=True)
        if not args.watch or status["status"] != "running":
            break
        # Windows sleep timers can pause during suspend. Re-evaluate wall time after wake.
        due = status["started"] + STEP * (1 + int((status["sampled"] - status["started"]) // STEP))
        while (remaining := due - time.time()) > 0:
            time.sleep(min(60, remaining))
