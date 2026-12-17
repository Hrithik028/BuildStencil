"""Build two tools with identical budgets and one history treatment."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from random import SystemRandom
from uuid import uuid4

from buildstencil.benchmark import evaluate
from buildstencil.coordinator import Coordinator
from buildstencil.mission_report import mission_report
from buildstencil.mission_store import MissionStore
from buildstencil.releases import Releases, replay_release
from buildstencil.scheduler import Scheduler


def run(root, case="parcel", prior=None):
    stem = {"parcel":"range", "room":"room", "loan":"loan"}[case]
    name = "ranges" if case == "parcel" else case
    suite = json.loads(Path(f"tests/qa/{case}.json").read_text(encoding="utf8"))
    task = json.loads(Path(f"docs/examples/{name}.json").read_text(encoding="utf8"))
    history = Path("artifacts/adaptive/136f88168051/A-2.zip")
    if case == "loan":
        if not prior or not prior.is_file():
            raise ValueError("Supply a private, single-mission Node database with a verified repair")
    else:
        package = history.read_bytes(), json.loads(history.with_suffix(".json").read_text())
        replay_release(*package)
    order = ["aided", "unaided"]
    SystemRandom().shuffle(order)
    root.mkdir(parents=True, exist_ok=False)
    if case == "loan":
        # Freeze once so a later checkpoint in the source cannot affect the second arm.
        snapshot = root / "history.db"
        with closing(sqlite3.connect(prior.resolve().as_uri()+"?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(snapshot)) as db:
            src.backup(db)
        prior = snapshot
    (root / "order.json").write_text(json.dumps(order), encoding="utf8")
    print(root, order, flush=True)
    for arm in order:
        folder = root / f"{stem}-pair" / arm
        store = MissionStore(folder / "missions.db")
        releases = Releases(store)
        if case == "loan":
            from buildstencil.operations import repair_lessons
            with closing(sqlite3.connect(prior.resolve().as_uri()+"?mode=ro", uri=True)) as src, closing(store.connect()) as db:
                src.backup(db)
                old, = db.execute("SELECT id FROM missions").fetchall()
                if db.execute("SELECT 1 FROM missions WHERE lease_token IS NOT NULL").fetchone():
                    raise ValueError("Active source mission")
                db.execute("DELETE FROM mission_schedule")
                db.commit()
            if not repair_lessons(store, [old["id"]], "node"):
                raise ValueError("No verified Node repair history")
        else:
            old = store.create(dict(json.loads(Path("docs/examples/durations.json").read_text()),
                                    request_id="history"))
            releases.save(old["id"], "A-2", package, revision=1)
        request = dict(task, request_id=case)
        if arm == "aided":
            request["learn_from"] = [old["id"]]
        mid = store.create(request)["id"]
        runner = Scheduler(store, lease_seconds=1200)
        try:
            runner.action(mid, dict(action="schedule", request_id="start", expected_revision=1))
            response = runner.tick(Coordinator(store))
            if response is None or response["id"] != mid:
                raise RuntimeError("Unexpected mission was scheduled")
            print(arm, response["status"], response["next_action"], flush=True)
        finally:
            runner.close()
        report = mission_report(store, mid)
        (folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        for row in report["releases"]:
            if row["status"] == "verified":
                archive, evidence = releases.get(mid, row["version"])
                (folder / "release.zip").write_bytes(archive)
                (folder / "release.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")
                break
    results = evaluate(root, suite)
    (root / "results.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    print(results["paired"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True,
                        help="Use up to 14 model calls per arm in fresh mission databases")
    parser.add_argument("--case", choices=["parcel", "room", "loan"], default="parcel")
    parser.add_argument("--prior", type=Path)
    args = parser.parse_args()
    run(Path("artifacts") / ("paired-" + uuid4().hex[:12]), args.case, args.prior)
