"""Seven-day, zero-model scheduler endurance trial in a dedicated directory."""
import argparse
from contextlib import closing
import json
import sqlite3
from pathlib import Path
import time

from buildstencil.coordinator import Coordinator
from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler

STEP = 21600
SLOTS = 29
PROBLEM = "Prevent missing items during a library shift handover."


def audit(folder, clock=time.time):
    """Recompute continuity from a consistent snapshot without advancing the trial."""
    uri = (folder / "endurance.db").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT id, deadline, calls, brief FROM missions
                             JOIN mission_schedule ON mid=id""").fetchall()
        if len(rows) != 1:
            raise ValueError("Expected one scheduled trial")
        mid, deadline, calls, brief = rows[0]
        brief = json.loads(brief)
        if (brief["problem"] != PROBLEM or brief["deliverable"] != "process"
                or brief["profile"] != "adaptive" or brief["limits"]["timebox_hours"] != 192):
            raise ValueError("Unexpected trial configuration")
        started = deadline - 192 * 3600
        checks = [row[0] for row in db.execute(
            """SELECT recorded_at FROM mission_events WHERE mission_id=? AND operation='checkpoint'
               AND length(trim(json_extract(response,'$.details.deliverable.markdown'))) > 0
               ORDER BY revision""", (mid,))]
        now = clock()
    due = started + STEP * (SLOTS - 1)
    slots = [int((at - started) // STEP) for at in checks]
    gaps = [b - a for a, b in zip([started] + checks, checks)]
    # A completed trial does not deteriorate when audited weeks later.
    if SLOTS - 1 not in slots:
        gaps.append(now - (checks[-1] if checks else started))
    missed = sorted(set(range(max(0, min(SLOTS, int((now - started) // STEP))))) - set(slots))
    issues = []
    if now < started or any(at > now for at in checks) or min(gaps) < 0:
        issues.append("clock_regression")
    if len(set(slots)) != len(slots) or set(slots) - set(range(SLOTS)):
        issues.append("invalid_slots")
    if calls != 0:
        issues.append("model_calls")
    if missed:
        issues.append("missed_slots")
    if max(gaps) > STEP + 600:
        issues.append("gap_exceeded")
    status = "incomplete" if issues else "passed" if len(checks) == SLOTS else "running"
    return dict(status=status, issues=issues, missed_slots=missed, coverage_intact=not issues,
                started=started, due=due, sampled=now, last_checkpoint=checks[-1] if checks else None,
                calls=calls, checkpoints=len(checks), expected=SLOTS, max_gap_seconds=max(gaps),
                scope="Synthetic process mission, scheduler reopened every six hours")


def sample(folder, clock=time.time):
    store = MissionStore(folder / "endurance.db", clock=clock)
    scheduler = Scheduler(store)
    try:
        mission = store.create(dict(profile="adaptive", request_id="week", deliverable="process",
                                    problem=PROBLEM,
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
        result = audit(folder, clock)
        tmp = folder / "progress.tmp"
        tmp.write_text(json.dumps(result, indent=2), encoding="utf8")
        tmp.replace(folder / "progress.json")
        return result
    finally:
        scheduler.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--watch", action="store_true")
    modes.add_argument("--audit", action="store_true", help="Read the trial database without sampling")
    args = parser.parse_args()
    if args.audit:
        try:
            status = audit(args.folder)
        except (sqlite3.Error, ValueError, KeyError, TypeError, OverflowError):
            parser.error("Missing or invalid endurance database")
        print(json.dumps(status))
        raise SystemExit({"passed": 0, "incomplete": 1, "running": 3}[status["status"]])
    while True:
        status = sample(args.folder)
        print(json.dumps(status), flush=True)
        if not args.watch or status["status"] != "running":
            break
        # Windows sleep timers can pause during suspend. Re-evaluate wall time after wake.
        due = status["started"] + STEP * (1 + int((status["sampled"] - status["started"]) // STEP))
        while (remaining := due - time.time()) > 0:
            time.sleep(min(60, remaining))
