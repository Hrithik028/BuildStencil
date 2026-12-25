import io
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

import pytest

from buildstencil.service import BuildStencilServer, JobStore
from buildstencil.verifier import load_demo
from buildstencil.workflow import ReplayError, read_demo_json, replay_artifact, run_job


TOKEN = "testBearerTokenForLocalService"
CORRECT = {"billing": "finance", "access": "it", "unknown": "manual_review"}
FAULTY = {**CORRECT, "unknown": "finance"}
PAYROLL = {**CORRECT, "payroll": "people_ops"}


def test_scheduler_health_endpoint_requires_owner_token_and_shows_heartbeat(tmp_path: Path) -> None:
    with BuildStencilServer(("127.0.0.1", 0), JobStore(tmp_path / "health.sqlite3"), TOKEN,
                            agent=lambda *_: {}) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        url = f"http://127.0.0.1:{server.server_port}/scheduler"
        with pytest.raises(HTTPError) as denied:
            urlopen(url)
        assert denied.value.code == 401
        request = Request(url, headers={"Authorization": f"Bearer {TOKEN}"})
        with urlopen(request) as response:
            health = json.load(response)
        assert health["state"] == "healthy"
        assert health["running_instances"] == 1 and health["capacity"] == 2
        server.shutdown()
        worker.join(timeout=3)


def test_http_job_repairs_failed_candidate_and_serves_verified_archive(tmp_path: Path) -> None:
    calls = []

    def agent(role: str, context: dict) -> dict:
        calls.append(role)
        if role == "planner":
            return {"in_scope": True, "explanation": "Matches the routing contract"}
        if role == "reviewer":
            assert all(check["passed"] for check in context["checks"])
            return {"approved": True, "explanation": "Every example passed"}
        if context.get("base_job_id"):
            assert context["base_routes"] == CORRECT
            if context["feedback"] is None:
                return {**PAYROLL, "access": "finance"}
            assert {item["criterion_id"] for item in context["feedback"]["failed_checks"]} == {"R2", "R3"}
            return PAYROLL
        if context["feedback"] is None:
            return FAULTY
        assert {item["criterion_id"] for item in context["feedback"]["failed_checks"]} == {"R4"}
        return CORRECT

    store_path = tmp_path / "jobs.sqlite3"
    with BuildStencilServer(("127.0.0.1", 0), JobStore(store_path), TOKEN, agent) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        base_url = f"http://127.0.0.1:{server.server_port}"

        def request(path: str, payload: dict | None = None):
            body = json.dumps(payload).encode() if payload is not None else None
            headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
            return urlopen(Request(base_url + path, data=body, headers=headers), timeout=5)

        def submit(payload: dict) -> dict:
            with request("/jobs", payload) as response:
                assert response.status == 202
                job_path = json.load(response)["url"]
            deadline = time.monotonic() + 5
            while True:
                with request(job_path) as response:
                    job = json.load(response)
                if job["status"] not in ("queued", "running") or time.monotonic() >= deadline:
                    assert job["status"] == "ready", job
                    return job
                time.sleep(0.02)

        try:
            with urlopen(base_url + "/healthz", timeout=5) as response:
                assert response.status == 200
            with pytest.raises(HTTPError) as denied:
                urlopen(base_url + "/jobs/00000000000000000000000000000000", timeout=5)
            assert denied.value.code == 401
            denied.value.close()

            job = submit({"request": load_demo()[0]})
            assert calls == ["planner", "builder", "builder", "reviewer"]
            with request(job["artifact_url"]) as response:
                assert response.headers["Content-Type"] == "application/zip"
                archive = response.read()
            with ZipFile(io.BytesIO(archive)) as package:
                assert sorted(package.namelist()) == [
                    "candidate.patch", "contract.json", "independent_examples.json",
                    "report.json", "router.py",
                ]
                assert json.loads(package.read("report.json")) == job["report"]
                assert b"--- a/demo/router_baseline.py" in package.read("candidate.patch")
                assert b"return DESTINATIONS.get(category.strip().casefold(), 'manual_review')" in (
                    package.read("router.py")
                )
                base_source = package.read("router.py")

            follow_up = submit({
                "request": read_demo_json("payroll_contract.json")["request"],
                "base_job_id": job["id"],
            })
            assert follow_up["base_job_id"] == job["id"]
            assert follow_up["report"]["added_criteria"] == ["R6"]
            assert calls == ["planner", "builder", "builder", "reviewer"] * 2
            with request(follow_up["artifact_url"]) as response:
                payroll_archive = response.read()
            with ZipFile(io.BytesIO(payroll_archive)) as package:
                assert package.read("baseline.py") == base_source
                assert b"+DESTINATIONS = {'billing': 'finance', 'access': 'it', 'payroll': 'people_ops'}" in (
                    package.read("candidate.patch")
                )
            with request(follow_up["verification_url"]) as response:
                replay = json.load(response)
            assert replay == {"status": "verified", "checks": follow_up["report"]["attempts"][-1]["checks"]}
            assert len(replay["checks"]) == 12
            assert calls == ["planner", "builder", "builder", "reviewer"] * 2

            with pytest.raises(HTTPError) as rejected:
                request("/jobs", {"request": "add payroll", "base_job_id": follow_up["id"]})
            assert rejected.value.code == 409
            rejected.value.close()
        finally:
            server.shutdown()
            worker.join(timeout=5)

    reopened = JobStore(store_path).get(job["id"], artifact=True)
    assert reopened["status"] == "ready"
    assert reopened["artifact"] == archive
    assert len(replay_artifact(archive).checks) == 10

    final_artifact = tmp_path / "payroll.zip"
    final_artifact.write_bytes(payroll_archive)
    offline = subprocess.run(
        [sys.executable, "-m", "buildstencil.replay", str(final_artifact)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    assert json.loads(offline.stdout) == replay


def test_replay_rejects_source_outside_the_template() -> None:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("report.json", json.dumps({"attempts": [{"proposal": CORRECT}]}))
        archive.writestr("contract.json", "{}")
        archive.writestr("independent_examples.json", "{}")
        archive.writestr("router.py", "raise RuntimeError('untrusted code ran')")
        archive.writestr("candidate.patch", "")
    with pytest.raises(ReplayError, match="validated routing proposal"):
        replay_artifact(buffer.getvalue())


def test_store_preserves_jobs_created_by_v02(tmp_path: Path) -> None:
    db_path = tmp_path / "jobs.sqlite3"
    db = sqlite3.connect(db_path)
    with db:
        db.execute(
            "CREATE TABLE jobs (id TEXT PRIMARY KEY, request TEXT, status TEXT, report TEXT, artifact BLOB)"
        )
        db.execute("INSERT INTO jobs VALUES ('older', 'existing request', 'ready', '{}', NULL)")
    db.close()

    job = JobStore(db_path).get("older")
    assert job["request"] == "existing request"
    assert job["status"] == "ready"
    assert job["base_job_id"] is None


def test_workflow_exhausts_retries_without_releasing_artifact() -> None:
    def agent(role: str, context: dict) -> dict:
        if role == "planner":
            return {"in_scope": True, "explanation": "Matches the routing contract"}
        assert role == "builder"
        return FAULTY

    status, evidence, artifact = run_job(load_demo()[0], agent)
    assert status == "failed"
    assert len(evidence["attempts"]) == 3
    assert artifact is None
