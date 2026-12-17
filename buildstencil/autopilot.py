"""Start or resume one budgeted mission and publish verified local deliverables."""
import argparse
from contextlib import closing
import json
import sqlite3
from pathlib import Path
import time
from uuid import uuid4

from buildstencil import canary
from buildstencil.coordinator import Coordinator
from buildstencil.mission_report import mission_report
from buildstencil.mission_store import MissionStore
from buildstencil.operations import assess
from buildstencil.releases import Releases, sha
from buildstencil.scheduler import Scheduler


def write(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    temp = path.with_name(uuid4().hex + ".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def encode(obj):
    return json.dumps(obj, indent=2, allow_nan=False).encode()


class Autopilot:
    def __init__(self, folder, brief, *, rehearse=False, clock=time.time):
        self.folder = folder
        self.rehearse = rehearse
        if folder.exists() and not (folder / "autopilot.db").exists() and any(folder.iterdir()):
            raise ValueError("Use a dedicated mission directory")
        self.store = MissionStore(folder / "autopilot.db", clock=clock)
        with closing(self.store.connect()) as db:
            ids = db.execute("SELECT id FROM missions").fetchall()
            if ids and (len(ids) != 1 or not db.execute(
                    "SELECT 1 FROM mission_events WHERE operation='create' AND request_id='autopilot-start'").fetchone()):
                raise ValueError("Unexpected mission database")
        self.mid = self.store.create(dict(brief, request_id="autopilot-start"))["id"]
        self.runner = Scheduler(self.store, lease_seconds=1200)
        if not self.runner.status(self.mid)["scheduled"]:
            self.runner.action(self.mid, dict(action="schedule", expected_revision=1, request_id="autopilot-go"))
        self.handler = Coordinator(self.store)

    def publish(self):
        report = mission_report(self.store, self.mid)
        assessment = assess(report)
        exports = []
        for row in assessment["versions"]:
            if not row["technical"]:
                continue
            version = row["version"]
            archive, proof = Releases(self.store).get(self.mid, version)
            digest = sha(archive)
            if digest != row["digest"]:
                raise ValueError("Release changed during export")
            root = self.folder / digest
            root.mkdir(exist_ok=True)
            package = root / "release.zip"
            write(package, archive)
            write(root / "release.json", encode(proof))
            entry = dict(version=version, digest=digest, archive=package.relative_to(self.folder).as_posix())
            exports.append(entry)
            if (self.rehearse and row["recommended"] and not report["feedback_pending"]
                    and report["status"] in ("active", "completed", "waiting_for_input")):
                receipt = root / f"canary-{report['revision']}.json"
                if not receipt.exists():
                    result = canary.run(self.store, self.mid, version)
                    write(receipt, encode(result))
                entry["canary"] = json.loads(receipt.read_text())
        with closing(self.store.connect()) as db:
            latest = db.execute("""SELECT response FROM mission_events WHERE mission_id=?
                AND operation='checkpoint' ORDER BY revision DESC LIMIT 1""", (self.mid,)).fetchone()
        details = json.loads(latest[0]).get("details", {}) if latest else {}
        if details.get("deliverable"):
            write(self.folder / "deliverable.json", encode(details["deliverable"]))
        status = dict(mission=self.mid, revision=report["revision"], status=report["status"],
                      decision=assessment["decision"], exports=exports,
                      next_action=report["next_action"], costs=report["costs"])
        write(self.folder / "report.json", encode(report))
        write(self.folder / "status.json", encode(status))
        return status

    def step(self, *, publish_only=False):
        # Fence competing supervisors separately from the scheduler's own mission lock.
        with closing(sqlite3.connect(self.folder / "supervisor.lock", timeout=0)) as fence:
            fence.execute("BEGIN IMMEDIATE")
            if not publish_only:
                self.runner.tick(self.handler)
            return self.publish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--watch", action="store_true", help="Poll for due work and evidence every 30 seconds")
    parser.add_argument("--publish-only", action="store_true", help="Leave scheduling to the authenticated service")
    parser.add_argument("--rehearse", action="store_true", help="Run local canary for observed winner only")
    args = parser.parse_args()
    if args.publish_only and not (args.directory / "autopilot.db").is_file():
        parser.error("Start the mission before using --publish-only")
    worker = Autopilot(args.directory, json.loads(args.brief.read_text(encoding="utf-8-sig")),
                       rehearse=args.rehearse)
    try:
        previous = None
        while True:
            status = worker.step(publish_only=args.publish_only)
            if status != previous:
                print(json.dumps(status), flush=True)
                previous = status
            if not args.watch or status["status"] not in ("active", "waiting_for_input"):
                break
            time.sleep(30)
    finally:
        worker.runner.close()
