"""A monitored, foreground loopback gateway to a verified networkless release."""

import argparse
import base64
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from buildstencil.browser import _PROXY
from buildstencil.containers import PYTHON_IMAGE, RUN_OPTIONS, docker, ensure_runtime
from buildstencil.mission_store import MissionStore
from buildstencil.projects import load_project
from buildstencil.releases import Releases, replay_release
from buildstencil.runtimes import detect_runtime, runtime_dockerfile, sandbox_storage


class DeploymentError(RuntimeError):
    pass


def _local_engine():
    # Check *before* replay, which itself builds and launches containers.
    endpoint = os.environ.get("DOCKER_HOST")
    if not endpoint or os.environ.get("DOCKER_CONTEXT"):
        probe = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        endpoint = probe.stdout.strip() if not probe.returncode else ""
    if os.environ.get("BUILDX_BUILDER") or not endpoint.startswith(("unix:///", "npipe:////./pipe/")):
        raise DeploymentError("local_docker_required")


@contextmanager
def _runtime(archive, name):
    files, _ = load_project(archive)
    runtime = detect_runtime(files)
    ensure_runtime(runtime)
    with TemporaryDirectory(prefix="stencil-release-") as directory:
        root = Path(directory)
        (root / "Dockerfile").write_bytes(runtime_dockerfile(runtime).encode())
        for path, text in files.items():
            destination = root / "project" / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(text.encode())
        built = docker("build", "--network=none", "--pull=false", "--tag", name,
                       "--label", f"buildstencil.local={name}", str(root), timeout=90)
    if built.returncode:
        raise DeploymentError("build_failed")
    try:
        launched = docker("run", *RUN_OPTIONS, *sandbox_storage(runtime), "--detach", "--network=none", "--name", name, name)
        if launched.returncode:
            raise DeploymentError("launch_failed")
        container_id = launched.stdout.strip()

        def fetch(method, path, body=b""):
            packet = {"method": method, "path": path, "body": base64.b64encode(body).decode()}
            response = docker("run", *RUN_OPTIONS, "--network", f"container:{container_id}",
                              "--interactive", PYTHON_IMAGE, "python", "-I", "-c", _PROXY,
                              input_text=json.dumps(packet), timeout=10)
            if response.returncode:
                raise DeploymentError("proxy_failed")
            status, mime, encoded = json.loads(response.stdout)
            return status, mime, base64.b64decode(encoded, validate=True)

        try:
            yield fetch
        finally:
            removed = docker("rm", "--force", container_id)
            if removed.returncode and "No such container" not in removed.stderr:
                raise DeploymentError("container_cleanup_failed")
    finally:
        if docker("image", "rm", name).returncode:
            raise DeploymentError("image_cleanup_failed")


class _Gateway(BaseHTTPRequestHandler):
    timeout = 3

    def log_message(self, *args):
        pass  # Never log request data.

    def do_GET(self):
        self._forward()

    def do_POST(self):
        self._forward()

    def _forward(self):
        origin = self.server.origin
        if (self.headers.get("Host") != origin[7:] or self.headers.get("Origin", origin) != origin
                or self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin", "same-site")
                or "Transfer-Encoding" in self.headers
                or not re.fullmatch(r"/[a-zA-Z0-9_./-]{0,160}", self.path)):
            return self.send_error(403)
        if self.command == "POST" and self.headers.get_content_type() != "application/json":
            return self.send_error(415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_error(400)
        if not 0 <= length <= 16384:
            return self.send_error(413)
        raw = self.rfile.read(length)
        if len(raw) != length:
            return self.send_error(400)
        try:
            status, mime, data = self.server.forward(self.command, self.path, raw)
        except Exception:
            self.server.failed = True
            return self.send_error(503)
        if not re.fullmatch(r"[a-zA-Z0-9+./;=_ -]{1,128}", mime):
            return self.send_error(502)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-src 'none'; "
                         "object-src 'none'; worker-src 'none'; form-action 'self'; base-uri 'none'; "
                         "frame-ancestors http://127.0.0.1:*")
        self.end_headers()
        self.wfile.write(data)


def _observations(db, mid, digest):
    # No raw notes, requests, arm labels, participant IDs or synthetic results.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trial_experiments'").fetchone():
        rows = db.execute("""SELECT revision, policy, bindings, decision FROM trial_experiments
                             WHERE mid=? AND decision IS NOT NULL ORDER BY revision DESC""", (mid,))
        for row in rows:
            if json.loads(row["policy"])["source"] != "observed":
                continue
            for arm, binding in json.loads(row["bindings"]).items():
                if binding != digest:
                    continue
                score = json.loads(row["decision"])["scores"][arm]
                return {"revision": row["revision"], "missing": len(score["missing"]),
                        **{k: score[k] for k in ("outcome", "successes", "errors", "gain",
                                                 "assisted", "violations", "crashes", "timeouts")}}
    return {"outcome": "unknown"}


class Deployments:
    def __init__(self, missions: MissionStore):
        self.store = missions
        self.releases = Releases(missions)
        with closing(missions.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS local_deployments (
                    id TEXT PRIMARY KEY, mid TEXT NOT NULL REFERENCES missions(id),
                    version TEXT NOT NULL, mode TEXT NOT NULL, state TEXT NOT NULL,
                    digest TEXT, url TEXT, updated_at REAL NOT NULL, stop_requested INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS deployment_history (
                    seq INTEGER PRIMARY KEY, deployment TEXT NOT NULL REFERENCES local_deployments(id),
                    version TEXT NOT NULL, digest TEXT, recorded_at REAL NOT NULL,
                    state TEXT NOT NULL, reason TEXT NOT NULL, latency_ms REAL, observed TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS by_deployment ON deployment_history(deployment, seq);
            """)

    def status(self, deployment):
        with closing(self.store.connect()) as db:
            row = db.execute("SELECT * FROM local_deployments WHERE id=?", (deployment,)).fetchone()
            if not row:
                raise LookupError("Deployment not found")
            return dict(row)

    def history(self, deployment, *, after=0):
        self.status(deployment)
        with closing(self.store.connect()) as db:
            records = db.execute("""SELECT * FROM deployment_history
                                    WHERE deployment=? AND seq>? ORDER BY seq LIMIT 200""",
                                 (deployment, after))
            return [dict(row) | {"observed": json.loads(row["observed"])} for row in records]

    def stop(self, deployment):
        with closing(self.store.connect()) as db, db:
            db.execute("""UPDATE local_deployments SET stop_requested=1
                          WHERE id=? AND state NOT IN ('failed','stopped')""", (deployment,))
        return self.status(deployment)

    def _emit(self, deployment, version, state, reason, *, digest=None, url=None, latency=None):
        now = self.store.clock()
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            mid = db.execute("SELECT mid FROM local_deployments WHERE id=?", (deployment,)).fetchone()[0]
            summary = _observations(db, mid, digest) if digest else {"outcome": "unknown"}
            db.execute("""UPDATE local_deployments SET version=?,state=?,digest=?,url=?,updated_at=?
                          WHERE id=?""", (version, state, digest, url, now, deployment))
            db.execute("""INSERT INTO deployment_history
                          (deployment, version, digest, recorded_at, state, reason, latency_ms, observed)
                          VALUES (?,?,?,?,?,?,?,?)""",
                       (deployment, version, digest, now, state, reason, latency, json.dumps(summary)))

    def _observed_winner(self, mid):
        from buildstencil.operations import assess, mission_report
        report = mission_report(self.store, mid)
        if report["status"] not in ("active", "waiting_for_input", "completed") or report["feedback_pending"]:
            raise DeploymentError("mission_requires_review")
        winners = [v for v in assess(report)["versions"] if v["recommended"]]
        if len(winners) != 1:
            raise DeploymentError("no_observed_winner")
        return winners[0]

    def _eligible(self, mid, version, mode, digest=None):
        if mode == "observed":
            winner = self._observed_winner(mid)
            if version != winner["version"] or (digest and digest != winner["digest"]):
                raise DeploymentError("observed_winner_changed")
            digest = winner["digest"]
        with closing(self.store.connect()) as db:
            mission = self.store._mission(db, mid)
            if mode in ("recommended", "observed") and mission["recommendation"] != version:
                raise DeploymentError("not_recommended")
        archive, evidence = self.releases.get(mid, version)
        if digest and evidence["digest"] != digest:
            raise DeploymentError("release_changed")
        if evidence.get("review", {}).get("approved") is not True:
            raise DeploymentError("review_required")
        return archive, evidence

    def _serve(self, deployment, mid, version, mode, port, interval, samples, announce):
        self._emit(deployment, version, "starting", "eligibility")
        archive, evidence = self._eligible(mid, version, mode)
        digest = evidence["digest"]
        self._emit(deployment, version, "checking", "replay", digest=digest)
        _local_engine()
        replay_release(archive, evidence)
        if self.status(deployment)["stop_requested"]:
            return "stop_requested"
        self._eligible(mid, version, mode, digest)
        name = "buildstencil-local-" + deployment
        with _runtime(archive, name) as fetch, HTTPServer(("127.0.0.1", port), _Gateway) as server:
            url = f"http://127.0.0.1:{server.server_port}"
            server.origin = url
            server.failed = False

            def guarded_request(*args):
                self._eligible(mid, version, mode, digest)
                response = fetch(*args)
                self._eligible(mid, version, mode, digest)
                return response

            server.forward = guarded_request
            count, next_sample = 0, 0
            while not self.status(deployment)["stop_requested"]:
                if server.failed:
                    raise DeploymentError("request_failed")
                if time.monotonic() >= next_sample:
                    start = time.monotonic()
                    code, _, _ = guarded_request("GET", "/healthz")
                    if code != 200:
                        raise DeploymentError("unhealthy")
                    latency = round(1000 * (time.monotonic() - start), 2)
                    self._emit(deployment, version, "running", "health_passed",
                               digest=digest, url=url, latency=latency)
                    count += 1
                    if count == 1:
                        announce(self.status(deployment))
                    if samples and count >= samples:
                        return "sample_limit"
                    next_sample = time.monotonic() + interval
                server.timeout = max(0, min(0.5, next_sample - time.monotonic()))
                server.handle_request()
            return "stop_requested"

    def run(self, mid, version, *, mode, fallback=None, port=0, interval=30, samples=0, announce=None):
        if mode == "observed":
            if version is not None or fallback is not None:
                raise ValueError("Observed mode selects its own winner and stops on lost eligibility")
            version = self._observed_winner(mid)["version"]
        elif mode not in ("preview", "recommended") or not version:
            raise ValueError("Select observed mode or supply a preview or recommended version")
        if not (type(port) is int and 0 <= port <= 65535 and type(interval) in (int, float) and 1 <= interval <= 3600
                and math.isfinite(interval) and type(samples) is int and samples >= 0):
            raise ValueError("Check port, sample count and interval (1–3600 seconds)")
        for item in (version,) if fallback is None else (version, fallback):
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", item):
                raise ValueError("Invalid version")
        if version == fallback:
            raise ValueError("Choose a different fallback")
        deployment = uuid4().hex
        with closing(self.store.connect()) as db, db:
            self.store._mission(db, mid)
            db.execute("""INSERT INTO local_deployments(id, mid, version, mode, state, updated_at)
                          VALUES (?,?,?,?,'starting',?)""",
                       (deployment, mid, version, mode, self.store.clock()))
        announce = announce or (lambda event: None)
        try:
            announce(self.status(deployment))
            for target in [version] + ([fallback] if fallback else []):
                try:
                    reason = self._serve(deployment, mid, target, mode, port, interval, samples, announce)
                except Exception as exc:
                    # Log stable reasons, never application output or credentials.
                    reason = str(exc) if isinstance(exc, DeploymentError) else type(exc).__name__
                    if (target != version or not fallback or reason.endswith("_cleanup_failed")
                            or self.status(deployment)["stop_requested"]):
                        self._emit(deployment, target, "failed", reason, digest=self.status(deployment)["digest"])
                        raise DeploymentError(reason) from exc
                    self._emit(deployment, target, "rollback", reason, digest=self.status(deployment)["digest"])
                else:
                    break
        except KeyboardInterrupt:
            reason = "interrupted"
        self._emit(deployment, self.status(deployment)["version"], "stopped", reason,
                   digest=self.status(deployment)["digest"])
        return self.status(deployment)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    run = subs.add_parser("run")
    run.add_argument("--mission", required=True)
    run.add_argument("--version")
    run.add_argument("--mode", choices=["preview", "recommended", "observed"], required=True)
    run.add_argument("--fallback")
    run.add_argument("--port", type=int, default=0)
    run.add_argument("--interval", type=float, default=30)
    run.add_argument("--samples", type=int, default=0, help="Stop after N successful health checks, 0 runs until stopped")
    for action in ("status", "history", "stop"):
        command = subs.add_parser(action)
        command.add_argument("--id", required=True)
        if action == "history":
            command.add_argument("--after", type=int, default=0)
    for command in subs.choices.values():
        command.add_argument("--db", required=True, type=Path)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("Use an existing mission database")
    try:
        service = Deployments(MissionStore(args.db))
        if args.action == "run":
            result = service.run(args.mission, args.version, mode=args.mode, fallback=args.fallback,
                                 port=args.port, interval=args.interval, samples=args.samples,
                                 announce=lambda row: print(json.dumps(row), flush=True))
        elif args.action == "history":
            result = service.history(args.id, after=args.after)
        elif args.action == "stop":
            result = service.stop(args.id)
        else:
            result = service.status(args.id)
        print(json.dumps(result))
    except (ValueError, LookupError, OSError, sqlite3.Error, DeploymentError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
