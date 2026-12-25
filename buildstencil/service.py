import argparse
import hmac
import json
import logging
import os
import re
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

from buildstencil.coordinator import Coordinator, latest_research
from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.scheduler import Scheduler
from buildstencil.trials import TrialStore
from buildstencil.projects import replay_project, run_project
from buildstencil.workflow import Agent, ReplayError, call_codex, replay_artifact, run_job


JOB_ID = re.compile(r"[a-f0-9]{32}")
JOB_PATH = re.compile(r"/jobs/([a-f0-9]{32})(/artifact|/verification)?")
MISSION_POST = re.compile(
    r"/missions(?:/([a-f0-9]{32})/(feedback|advance|actions|experiments(?:/[a-zA-Z0-9_-]{1,100}/(?:lock|trials))?))?"
)
MISSION_GET = re.compile(
    r"/missions/([a-f0-9]{32})(?:/(timeline(?:\?after=([0-9]{1,18}))?|hypotheses|report|strategy|deliverable|evaluation|discovery|assessment"
    r"|experiments/[a-zA-Z0-9_-]{1,100}/results|releases/[a-zA-Z0-9_-]{1,80}/artifact))?"
)
MAX_MISSION_BYTES = 128 * 1024
MAX_PENDING_JOBS = 10
MAX_REQUEST_BYTES = 4096
LOGGER = logging.getLogger(__name__)


class JobStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(self.connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL,
                    report TEXT, artifact BLOB, base_job_id TEXT, kind TEXT NOT NULL DEFAULT 'router'
                )"""
            )
            columns = {column["name"] for column in db.execute("PRAGMA table_info(jobs)")}
            if "base_job_id" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN base_job_id TEXT")
            if "kind" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN kind TEXT NOT NULL DEFAULT 'router'")
            db.execute(
                "UPDATE jobs SET status = 'failed', report = ? WHERE status = 'running'",
                (json.dumps({"error": "Service restarted while this job was running"}),),
            )

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def submit(self, request: str, base_job_id: str | None = None, *, kind: str = "router") -> str | None:
        job_id = uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            pending = db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'queued'").fetchone()[0]
            if pending >= MAX_PENDING_JOBS:
                return None
            db.execute(
                "INSERT INTO jobs (id, request, status, base_job_id, kind) VALUES (?, ?, 'queued', ?, ?)",
                (job_id, request, base_job_id, kind),
            )
        return job_id

    def claim(self) -> sqlite3.Row | None:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT id, request, base_job_id, kind FROM jobs WHERE status = 'queued' ORDER BY rowid LIMIT 1"
            ).fetchone()
            if job is not None:
                db.execute("UPDATE jobs SET status = 'running' WHERE id = ?", (job["id"],))
            return job

    def finish(self, job_id: str, status: str, report: dict, artifact: bytes | None) -> None:
        with closing(self.connect()) as db, db:
            db.execute(
                "UPDATE jobs SET status = ?, report = ?, artifact = ? WHERE id = ?",
                (status, json.dumps(report), artifact, job_id),
            )

    def get(self, job_id: str, *, artifact: bool = False) -> sqlite3.Row | None:
        fields = "status, artifact, base_job_id, kind" if artifact else "id, request, status, report, base_job_id, kind"
        with closing(self.connect()) as db:
            return db.execute(f"SELECT {fields} FROM jobs WHERE id = ?", (job_id,)).fetchone()


class BuildStencilServer(ThreadingHTTPServer):
    def __init__(
        self, address: tuple[str, int], store: JobStore, token: str, agent: Agent = call_codex
    ) -> None:
        self.store = store
        self.missions = MissionStore(store.path)
        self.coordinator = Coordinator(self.missions, agent=agent)
        self.scheduler = Scheduler(self.missions)
        key = os.environ.get("BUILDSTENCIL_OBSERVER_KEY", "")
        observers = {"local": key} if len(key) >= 32 and key != token else {}
        self.trials = TrialStore(self.missions, self.coordinator.releases.digest, observers)
        self.token = ("Bearer " + token).encode("ascii")
        self.agent = agent
        self.stopping = Event()
        self.work_available = Event()
        self.worker = Thread(target=self.process_jobs, daemon=True, name="buildstencil-worker")
        super().__init__(address, JobHandler)
        self.worker.start()
        self.scheduler.start(self.coordinator, workers=min(2, self.scheduler.capacity()))

    def process_jobs(self) -> None:
        while not self.stopping.is_set():
            self.work_available.clear()
            job = self.store.claim()
            if job is None:
                self.work_available.wait(timeout=1)
                continue
            try:
                status, report, artifact = self.run_job(job)
            except Exception:
                LOGGER.exception("Job %s failed internally", job["id"])
                status, report, artifact = "failed", {"error": "Internal verification error"}, None
            self.store.finish(job["id"], status, report, artifact)

    def run_job(self, job: sqlite3.Row) -> tuple[str, dict, bytes | None]:
        if job["kind"] == "project":
            return run_project(job["request"], self.agent)
        base_job_id = job["base_job_id"]
        if base_job_id is None:
            return run_job(job["request"], self.agent)
        parent = self.store.get(base_job_id, artifact=True)
        if parent is None or parent["status"] != "ready" or parent["artifact"] is None:
            return "failed", {"error": "Baseline artifact is unavailable"}, None
        return run_job(job["request"], self.agent, base=(base_job_id, parent["artifact"]))

    def server_close(self) -> None:
        self.scheduler.close()
        self.stopping.set()
        self.work_available.set()
        super().server_close()
        if self.worker.ident is not None:
            self.worker.join(timeout=1)


class JobHandler(BaseHTTPRequestHandler):
    server: BuildStencilServer
    timeout = 10

    def authorized(self) -> bool:
        provided = self.headers.get("Authorization", "").encode("utf-8")
        if hmac.compare_digest(provided, self.server.token):
            return True
        self.send_json(401, {"error": "Authorization required"})
        # Avoid resetting the Windows TCP connection with a small unread POST
        # after sending the refusal. Never parse or log unauthenticated bodies.
        self.close_connection = True
        if self.command == "POST" and not self.headers.get("Transfer-Encoding"):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if 0 < length <= MAX_MISSION_BYTES:
                    self.connection.settimeout(0.25)
                    self.rfile.read(length)
            except (ValueError, OSError):
                pass
        return False

    def do_POST(self) -> None:
        if not self.authorized():
            return
        mission = MISSION_POST.fullmatch(self.path)
        if mission:
            self.post_mission(*mission.groups())
            return
        if self.path != "/jobs":
            self.send_json(404, {"error": "Unknown endpoint"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST_BYTES:
                raise ValueError("Provide a JSON body of 1 to 4096 bytes")
            body = json.loads(self.rfile.read(length))
            request = body["request"]
            if not isinstance(request, str) or not request.strip():
                raise ValueError("Provide a non-empty request string")
            request.encode("utf-8")
        except (ValueError, KeyError, TypeError, RecursionError):
            self.send_json(400, {"error": "Provide a JSON object with a non-empty request string (max 4096 bytes)"})
            return
        base_job_id = body.get("base_job_id")
        kind = body.get("kind", "router")
        if kind not in ("router", "project"):
            self.send_json(400, {"error": "kind must be router or project"})
            return
        if kind == "project" and base_job_id is not None:
            self.send_json(400, {"error": "base_job_id is supported for router jobs"})
            return
        if base_job_id is not None:
            if not isinstance(base_job_id, str) or not JOB_ID.fullmatch(base_job_id):
                self.send_json(400, {"error": "base_job_id must be a job ID"})
                return
            base = self.server.store.get(base_job_id)
            if base is None:
                self.send_json(404, {"error": "Baseline job not found"})
                return
            if base["status"] != "ready" or base["base_job_id"] is not None or base["kind"] != "router":
                self.send_json(409, {"error": "Choose a ready first-routing job as the baseline"})
                return
        job_id = self.server.store.submit(request, base_job_id, kind=kind)
        if job_id is None:
            self.send_json(429, {"error": "Job queue is full"})
            return
        self.server.work_available.set()
        self.send_json(202, {"id": job_id, "status": "queued", "url": f"/jobs/{job_id}"})

    def post_mission(self, mid: str | None, operation: str | None) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_MISSION_BYTES:
                raise ValueError("Provide a mission request of 1 to 131072 bytes")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Provide a JSON object")
            json.dumps(body, allow_nan=False, ensure_ascii=False).encode("utf-8")
            if mid is None:
                result = self.server.missions.create(body)
            elif operation == "actions":
                result = self.server.scheduler.action(mid, body)
            elif operation == "experiments":
                result = self.server.trials.freeze(mid, body)
            elif operation.startswith("experiments/"):
                _, exp, verb = operation.split("/")
                handler = self.server.trials.lock if verb == "lock" else self.server.trials.record
                result = handler(mid, exp, body)
            else:
                result = self.server.missions.record(mid, operation, body)
        except Conflict as error:
            self.send_json(409, {"error": str(error)})
        except LookupError:
            self.send_json(404, {"error": "Mission not found"})
        except (TypeError, RecursionError, UnicodeError):
            self.send_json(400, {"error": "Invalid mission request"})
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        else:
            self.send_json(201 if mid is None else 200, result)

    def do_GET(self) -> None:
        if self.path == "/healthz":
            if self.server.worker.is_alive():
                self.send_json(200, {"status": "ok"})
            else:
                self.send_json(503, {"status": "worker_unavailable"})
            return
        if not self.authorized():
            return
        if self.path == "/scheduler":
            self.send_json(200, self.server.scheduler.health())
            return
        mission = MISSION_GET.fullmatch(self.path)
        if mission:
            mid, operation, after = mission.groups()
            try:
                result = self.read_mission(mid, operation, after)
            except LookupError:
                self.send_json(404, {"error": "Mission not found"})
            except Conflict as error:
                self.send_json(409, {"error": str(error)})
            else:
                if result is not None:
                    self.send_json(200, result)
            return
        match = JOB_PATH.fullmatch(self.path)
        if match is None:
            self.send_json(404, {"error": "Unknown endpoint"})
            return
        job_id, action = match.groups()
        job = self.server.store.get(job_id, artifact=action is not None)
        if job is None:
            self.send_json(404, {"error": "Job not found"})
        elif action is not None and job["status"] != "ready":
            self.send_json(409, {"error": "No verified artifact is ready", "status": job["status"]})
        elif action == "/verification":
            try:
                if job["artifact"] is None:
                    raise ReplayError("Stored artifact is unavailable")
                checks = (
                    replay_project(job["artifact"]) if job["kind"] == "project"
                    else replay_artifact(job["artifact"]).checks
                )
            except ReplayError as error:
                self.send_json(409, {"error": str(error)})
                return
            self.send_json(200, {"status": "verified", "checks": checks})
        elif action == "/artifact":
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="buildstencil-{job_id}.zip"')
            self.send_header("Content-Length", str(len(job["artifact"])))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(job["artifact"])
        else:
            payload = dict(job)
            payload["report"] = json.loads(job["report"]) if job["report"] else None
            if job["status"] == "ready":
                payload["artifact_url"] = f"/jobs/{job_id}/artifact"
                payload["verification_url"] = f"/jobs/{job_id}/verification"
            self.send_json(200, payload)

    def read_mission(self, mid, operation, after):
        store = self.server.missions
        if operation is None:
            state = store.get(mid)
            schedule = self.server.scheduler.status(mid)
            state["schedule"] = schedule
            if schedule["scheduled"]:
                state.update(next_action=schedule["next_action"], status=schedule["status"])
                state["mode"] = state.get("profile", "research")
                state["phase"] = "running" if schedule["active"] else schedule["status"]
                from buildstencil.mission_report import mission_report
                state["releases"] = mission_report(store, mid)["releases"]
            return state
        if operation.startswith("timeline"):
            return store.timeline(mid, after=int(after or 0))
        if operation == "hypotheses":
            return latest_research(store, mid)
        if operation in ("strategy", "deliverable", "evaluation", "discovery"):
            from buildstencil.experiments import latest_output
            return latest_output(store, mid, operation)
        if operation == "assessment":
            from buildstencil.operations import assess
            from buildstencil.mission_report import mission_report
            return assess(mission_report(store, mid))
        if operation == "report":
            from buildstencil.mission_report import mission_report
            return mission_report(store, mid)
        _, key, verb = operation.split("/")
        if verb == "results":
            return self.server.trials.results(mid, key)
        archive, _ = self.server.coordinator.releases.get(mid, key)
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="{key}.zip"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(archive)))
        self.end_headers()
        self.wfile.write(archive)

    def send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local BuildStencil job service.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--db", type=Path, default=Path("artifacts/service/jobs.sqlite3"))
    args = parser.parse_args()
    token = os.environ.get("BUILDSTENCIL_TOKEN", "")
    if len(token) < 24 or not token.isascii() or not token.isalnum():
        parser.error("Set BUILDSTENCIL_TOKEN to at least 24 ASCII letters or digits")
    with BuildStencilServer((args.host, args.port), JobStore(args.db), token) as server:
        print(f"BuildStencil listening on http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
