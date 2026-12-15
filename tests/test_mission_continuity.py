import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.missions import evaluate_snapshot
from buildstencil.service import BuildStencilServer, JobStore
from docs.examples.mission import example, snapshot


CREATE = {"request_id": "create", **example["mission"]}
FEEDBACK = {"request_id": "note", "expected_revision": 1,
            "source": "owner", "text": "Compare complete replies only."}


def advance(revision, scenario):
    return {"request_id": f"step-{revision}", "expected_revision": revision,
            "snapshot": snapshot(scenario)}


def test_restart_replay_keeps_sibling_candidates_and_legacy_artifacts(tmp_path):
    path = tmp_path / "state.sqlite3"
    jobs = JobStore(path)
    job_id = jobs.submit("original")
    jobs.finish(job_id, "ready", {}, b"legacy-zip")
    store = MissionStore(path)
    created = store.create(CREATE)
    mid = created["id"]
    first = store.record(mid, "advance", advance(1, "base"))
    assert first["result"]["winner"] == "A"
    # Simulate a committed response lost in transit.
    store = MissionStore(path)
    assert store.create(CREATE) == created
    assert store.record(mid, "advance", advance(1, "base")) == first
    assert store.record(mid, "advance", advance(2, "reverse"))["result"]["winner"] == "B"
    unknown = store.record(mid, "advance", advance(3, "missing"))
    assert unknown["result"]["decision"] == "unknown"
    state = store.get(mid)
    assert state["recommendation"] is None and state["revision"] == 4
    assert state["iterations"] == 3 and set(state["candidates"]) == {"A", "B"}
    events = store.timeline(mid, after=1)["events"]
    assert [e["revision"] for e in events] == [2, 3, 4]
    for event in events:
        assert evaluate_snapshot(event["input"]["snapshot"]) == event["response"]["result"]
    assert JobStore(path).get(job_id, artifact=True)["artifact"] == b"legacy-zip"


def test_idempotency_and_conflicts_are_atomic(tmp_path):
    store = MissionStore(tmp_path / "state.db")
    mid = store.create(CREATE)["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(lambda _: store.record(mid, "feedback", FEEDBACK), range(8)))
    assert all(reply == replies[0] for reply in replies)
    assert store.get(mid)["revision"] == 2
    with pytest.raises(Conflict):
        store.record(mid, "feedback", FEEDBACK | {"text": "changed under the same key"})
    with pytest.raises(Conflict):
        store.record(mid, "advance", advance(1, "base"))
    with pytest.raises(Conflict):
        store.create(CREATE | {"problem": "different"})
    assert len(store.timeline(mid)["events"]) == 2


def test_changed_rule_requires_a_new_protocol_and_preserves_history(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create(CREATE)["id"]
    first = store.record(mid, "advance", advance(1, "base"))
    changed = advance(2, "base")
    payload = changed["snapshot"]
    payload["policy"]["required_successes"] = 5
    with pytest.raises(Conflict):
        store.record(mid, "advance", changed)
    assert store.get(mid)["iterations"] == 1
    payload["policy"]["protocol_id"] = "stricter-v2"
    for trial in payload["trials"]:
        trial["protocol_id"] = "stricter-v2"
    assert store.record(mid, "advance", changed)["result"]["decision"] == "retain"
    assert store.get(mid)["protocol_id"] == "stricter-v2"
    assert store.timeline(mid)["events"][1]["response"] == first


def test_timeline_pagination_and_candidate_budget(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create(CREATE | {"max_candidates_per_experiment": 1})["id"]
    with pytest.raises(Conflict):
        store.record(mid, "advance", advance(1, "base"))
    for i in range(1, 23):
        store.record(mid, "feedback", FEEDBACK | {"expected_revision": i, "request_id": str(i)})
    first = store.timeline(mid)
    second = store.timeline(mid, after=first["next_after"])
    assert [e["revision"] for e in first["events"] + second["events"]] == list(range(1, 24))
    assert second["next_after"] is None


def test_limits_and_active_lease_survive_reopen(tmp_path):
    path = tmp_path / "missions.db"
    now = 1000
    store = MissionStore(path, clock=lambda: now)
    mid = store.create(CREATE | {"max_iterations": 1})["id"]
    with sqlite3.connect(path) as db:
        db.execute("UPDATE missions SET lease_token = 'worker', lease_until = 1010 WHERE id = ?", (mid,))
    store = MissionStore(path, clock=lambda: now)
    with pytest.raises(Conflict):
        store.record(mid, "advance", advance(1, "base"))
    now += 11
    store.record(mid, "advance", advance(1, "base"))
    with pytest.raises(Conflict):
        store.record(mid, "advance", advance(2, "reverse"))
    other = store.create({"request_id": "short", "problem": "Test", "timebox_hours": 1})
    now += 3600
    with pytest.raises(Conflict):
        store.record(other["id"], "advance", advance(1, "base"))


@contextmanager
def service(path):
    with BuildStencilServer(("127.0.0.1", 0), JobStore(path), "local-test") as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()

        def request(route, body=None, token="local-test"):
            data = None if body is None else json.dumps(body).encode()
            req = Request(f"http://127.0.0.1:{server.server_port}{route}", data=data,
                          headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            try:
                response = urlopen(req, timeout=5)
            except HTTPError as error:
                response = error
            with response:
                return response.status, json.load(response)
        try:
            yield request
        finally:
            server.shutdown()
            worker.join(5)


def test_manual_http_loop(tmp_path):
    path = tmp_path / "service.db"
    with service(path) as request:
        assert request("/missions", CREATE, token="wrong")[0] == 401
        assert request("/missions", {"problem": "missing request ID"})[0] == 400
        status, created = request("/missions", CREATE)
        assert status == 201
        url = created["url"]
        assert request(url + "/feedback", FEEDBACK)[0] == 200
        assert request(url + "/feedback", FEEDBACK)[0] == 200
        assert request(url + "/advance", advance(1, "base"))[0] == 409
        unsafe = advance(2, "base")
        unsafe["snapshot"]["policy"]["source"] = "observed"
        assert request(url + "/advance", unsafe)[0] == 400
        status, result = request(url + "/advance", advance(2, "base"))
        assert status == 200 and result["result"]["winner"] == "A"
    with service(path) as request:
        assert request(url + "/advance", advance(2, "base")) == (200, result)
        assert request(url)[1]["recommendation"] is None
        timeline = request(url + "/timeline?after=1")[1]
        assert [e["operation"] for e in timeline["events"]] == ["feedback", "advance"]
        assert request("/missions/" + "0" * 32)[0] == 404
