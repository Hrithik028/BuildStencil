"""Local lifecycle and outcome monitoring. Real smoke test requires BUILDSTENCIL_LIVE_SMOKE=1."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from http.client import HTTPConnection
import json
import os
from threading import Event
from unittest.mock import MagicMock

import pytest

from buildstencil import deployments
from buildstencil.deployments import Deployments, DeploymentError
from buildstencil.mission_store import MissionStore
from buildstencil.pilots import contract, source
from buildstencil.releases import sha, verify_candidate
from buildstencil.trials import TrialStore


@pytest.fixture
def setup(tmp_path):
    store = MissionStore(tmp_path / "state.db")
    mid = store.create({"problem": "Which rehearsal options work?", "request_id": "start"})["id"]
    service = Deployments(store)
    TrialStore(store, service.releases.digest)
    for version in ("V1", "B1"):
        archive = version.encode()
        evidence = {"digest": sha(archive), "review": {"approved": True}}
        service.releases.save(mid, version, (archive, evidence), revision=1)
    return service, mid


@pytest.fixture
def mock_runtime(monkeypatch):
    launches = []
    closed = []
    events = []

    @contextmanager
    def runtime(archive, name):
        launches.append((archive, name))

        def fetch(method, path, body=b""):
            assert path == "/healthz"
            result = events.pop(0) if events else 200
            return result, "text/plain", b""

        try:
            yield fetch
        finally:
            closed.append(archive)

    monkeypatch.setattr(deployments, "_local_engine", lambda: None)
    replay = MagicMock(return_value=[])
    monkeypatch.setattr(deployments, "replay_release", replay)
    monkeypatch.setattr(deployments, "_runtime", runtime)
    server = MagicMock()
    server.return_value.__enter__.return_value.server_port = 9080
    monkeypatch.setattr(deployments, "HTTPServer", server)
    return launches, closed, events, replay


def recommend(service, mid, version):
    with closing(service.store.connect()) as db, db:
        db.execute("UPDATE missions SET recommendation=? WHERE id=?", (version, mid))


def suspend(service, mid, version):
    with closing(service.store.connect()) as db, db:
        db.execute("INSERT INTO trial_suspensions VALUES (?,?,?)", (mid, service.releases.digest(db, mid, version), "unsafe"))


def test_observed_selects_verified_winner_and_rechecks_after_replay(setup, mock_runtime, monkeypatch):
    from buildstencil import operations
    from tests.test_operations import fixture
    service, mid = setup
    launches, _, checks, replay = mock_runtime
    recommend(service, mid, "V1")
    with pytest.raises(DeploymentError, match="no_observed_winner"):
        service.run(mid, None, mode="observed")
    report = dict(fixture(), status="active", feedback_pending=False, recommendation="V1")
    report["releases"][0].update(version="V1", digest=sha(b"V1"))
    report["comparisons"][0]["version_digests"]["candidate"] = sha(b"V1")
    monkeypatch.setattr(operations, "mission_report", lambda *_: report)
    checks.append(200)
    assert service.run(mid, None, mode="observed", samples=1)["version"] == "V1"
    replay.side_effect = lambda *_: report.update(feedback_pending=True)
    with pytest.raises(DeploymentError, match="mission_requires_review"):
        service.run(mid, None, mode="observed", samples=1)
    assert [archive for archive, _ in launches] == [b"V1"]


def test_explicit_modes_fail_closed_and_replay_each_leg(setup, mock_runtime):
    service, mid = setup
    launched, closed, checks, replay = mock_runtime
    with pytest.raises(ValueError):
        service.run(mid, "V1", mode="automatic")
    with pytest.raises(DeploymentError, match="not_recommended"):
        service.run(mid, "V1", mode="recommended", samples=1)
    assert not launched and not replay.called
    checks.extend([503, 200])
    result = service.run(mid, "V1", mode="preview", fallback="B1", samples=1)
    assert result["state"] == "stopped" and result["version"] == "B1"
    assert closed == [b"V1", b"B1"] and replay.call_count == 2
    assert service.store.get(mid)["recommendation"] is None
    fresh = Deployments(MissionStore(service.store.path))
    history = fresh.history(result["id"])
    assert [row["reason"] for row in history if row["state"] == "rollback"] == ["unhealthy"]
    assert history[-1]["digest"] == sha(b"B1")
    assert fresh.history(result["id"], after=history[-2]["seq"]) == [history[-1]]


def test_recommended_rollback_cannot_bypass_pointer(setup, mock_runtime):
    service, mid = setup
    launches, closed, events, _ = mock_runtime
    recommend(service, mid, "V1")
    events.append(503)
    with pytest.raises(DeploymentError, match="not_recommended"):
        service.run(mid, "V1", mode="recommended", fallback="B1", samples=1)
    assert closed == [b"V1"] and len(launches) == 1
    assert service.store.get(mid)["recommendation"] == "V1"


def test_withdrawal_during_replay_prevents_exposure(setup, mock_runtime):
    service, mid = setup
    launched, _, _, replay = mock_runtime
    recommend(service, mid, "V1")
    replay.side_effect = lambda *_: recommend(service, mid, None)
    with pytest.raises(DeploymentError, match="not_recommended"):
        service.run(mid, "V1", mode="recommended", samples=1)
    assert not launched


def test_suspended_or_changed_release_never_runs(setup, mock_runtime):
    service, mid = setup
    suspend(service, mid, "B1")
    with closing(service.store.connect()) as db, db:
        db.execute("UPDATE product_releases SET archive=? WHERE mid=? AND version='V1'", (b"bad", mid))
    for version in ("B1", "V1"):
        with pytest.raises(DeploymentError):
            service.run(mid, version, mode="preview", samples=1)
    assert not mock_runtime[0]


def test_replay_refusal_stays_private(setup, mock_runtime):
    service, mid = setup
    mock_runtime[-1].side_effect = ValueError("private replay details")
    states = []
    with pytest.raises(DeploymentError):
        service.run(mid, "V1", mode="preview", samples=1, announce=states.append)
    rows = service.history(states[0]["id"])
    assert rows[-1]["state"] == "failed"
    assert "private" not in json.dumps(rows) and not mock_runtime[0]


def test_monitor_stops_after_suspension(setup, mock_runtime, monkeypatch):
    service, mid = setup
    states = []
    counter = iter(range(0, 200, 2))
    monkeypatch.setattr(deployments.time, "monotonic", lambda: next(counter))

    def mention(event):
        states.append(event)
        if event["state"] == "running":
            suspend(service, mid, "V1")

    with pytest.raises(DeploymentError):
        service.run(mid, "V1", mode="preview", interval=1, samples=3, announce=mention)
    history = service.history(states[0]["id"])
    assert [r["state"] for r in history][-2:] == ["running", "failed"]
    assert mock_runtime[1] == [b"V1"]


def test_external_stop_is_idempotent_and_records_only_observed_aggregate(setup, mock_runtime):
    service, mid = setup
    score = {"successes": 2, "outcome": "unknown", "errors": 1, "assisted": 1, "violations": 0,
             "missing": ["hidden-case"], "gain": None, "timeouts": 0, "crashes": 0}
    with closing(service.store.connect()) as db, db:
        for revision, channel in enumerate(("observed", "synthetic"), start=1):
            db.execute("""INSERT INTO trial_experiments
                          (mid,exp,policy,instructions,frozen_digest,revision,bindings,decision)
                          VALUES (?,?,?,?,?,?,?,?)""", (mid, channel, json.dumps({"source": channel}),
                          "private", "hash", revision, json.dumps({"A": sha(b"V1")}),
                          json.dumps({"scores": {"A": score | {"successes": 2 * revision}}})))
    fresh = Deployments(MissionStore(service.store.path))

    def notify(row):
        if row["state"] == "running":
            fresh.stop(row["id"])
            fresh.stop(row["id"])

    result = service.run(mid, "V1", mode="preview", announce=notify)
    rows = fresh.history(result["id"])
    assert rows[-1]["reason"] == "stop_requested"
    assert rows[-1]["observed"]["successes"] == 2
    assert rows[-1]["observed"]["missing"] == 1
    assert "hidden-case" not in json.dumps(rows)
    assert len(mock_runtime[1]) == 1


def test_remote_engines_rejected(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote.invalid:9999")
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    with pytest.raises(DeploymentError, match="local_docker_required"):
        deployments._local_engine()


@pytest.mark.skipif(os.getenv("BUILDSTENCIL_LIVE_SMOKE") != "1", reason="Opt-in Docker and Chrome")
def test_live_loopback_deployment_serves_verified_zip_and_shuts_down(tmp_path):
    store = MissionStore(tmp_path / "live.db")
    mid = store.create({"problem": "Verify scheduling", "request_id": "test"})["id"]
    app = Deployments(store)
    TrialStore(store, app.releases.digest)
    files = source("V1")

    def reviewer(candidate, checks, results, observed):
        return {"approved": candidate == files and bool(observed), "explanation": "Fixture match"}

    package = verify_candidate(files, contract("V1"), reviewer)
    app.releases.save(mid, "V1", package, revision=1)
    ready = Event()
    active = []

    def announce(event):
        if event["state"] == "running":
            active.append(event)
            ready.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(app.run, mid, "V1", mode="preview", samples=20, interval=2, announce=announce)
        if not ready.wait(90):
            task.result(timeout=10)
            pytest.fail("No deployment announced")
        row = active[0]
        assert row["url"].startswith("http://127.0.0.1:")
        port = int(row["url"].rsplit(":", 1)[1])

        def fetch(method, path, body=None, **headers):
            with closing(HTTPConnection("127.0.0.1", port, timeout=20)) as conn:
                conn.request(method, path, body=body, headers=headers)
                with conn.getresponse() as response:
                    return response.status, response.read()

        try:
            assert fetch("GET", "/")[0] == 200
            assert fetch("GET", "/", Host="elsewhere.invalid")[0] == 403
            assert fetch("POST", "/compare", "{}", Origin="https://elsewhere.invalid")[0] == 403
            status, data = fetch("POST", "/compare", '{"rows":[["mon","thu"],["thu"]]}',
                                 **{"Content-Type": "application/json"})
            assert status == 200 and json.loads(data)["common"] == ["thu"]
            suspend(app, mid, "V1")
            with pytest.raises(DeploymentError):
                task.result(timeout=20)
        finally:
            app.stop(row["id"])
    history = app.history(row["id"])
    assert history[-1]["state"] == "failed"
    assert any(event["latency_ms"] is not None for event in history)
    assert app.status(row["id"])["url"] is None
    with pytest.raises(OSError):
        fetch("GET", "/")
