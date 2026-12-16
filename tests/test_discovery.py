import json

import pytest

from buildstencil.agents import AgentError
from buildstencil.coordinator import Coordinator
from buildstencil.discovery import discover
from buildstencil.experiments import latest_output
from buildstencil.mission_report import mission_report
from buildstencil.mission_store import MissionStore
from buildstencil.missions import intake
from buildstencil.scheduler import Scheduler
from tests.test_mission_continuity import service


REQUEST = dict(profile="discovery", problem="Readers forget chapters.", request_id="first",
               constraints=["Use only paper."], success_metric="Unaided recall after a week")


def proposal():
    return dict(
        route="investigation", rationale="Check current habits.", audience="Readers",
        outcome="Retain ideas", current_workflow="Unknown review routine",
        observations=[dict(source_id="problem", quote="forget chapters")],
        assumptions=["Chapters are comparable."], questions=["When do readers review?"],
        cause_a=dict(possible_cause="No practice", test="Recall immediately", falsifier="No gain"),
        cause_b=dict(possible_cause="Long delay", test="Shorten delay", falsifier="Unchanged recall"),
        measurement=dict(metric="Unaided recall after a week", baseline_method="Score usual practice",
                         success_rule="At least 4 out of 5", guardrail="Under ten minutes"),
        manual=dict(intervention="Summarize", trial="Match chapters", reject_if="Too slow"),
        alternative=dict(intervention="Peer quiz", trial="Swap order", reject_if="Poor recall"),
        next_step="Score the first chapter.")


@pytest.mark.parametrize("bad", [
    {"questions": []}, {"assumptions": []}, {"route": "deploy"}, {"execute": True},
    {"observations": [{"quote": "forged", "source_id": "problem"}]},
    {"observations": [{"quote": "forget chapters", "source_id": "missing"}]},
    {"observations": []}, {"measurement": {"metric": "unclear"}},
    {"cause_b": proposal()["cause_a"]}, {"alternative": proposal()["manual"]},
])
def test_invalid_proposals_are_rejected(bad):
    with pytest.raises(AgentError):
        discover(intake(REQUEST), [], lambda *_: proposal() | bad, {}, 100)


def test_only_current_sources_can_be_cited():
    rows = [{"id": "old", "text": "Too late", "expires_at": 1},
            {"id": "fresh", "text": "One attempt"}, {"id": "repeated", "text": "One attempt"}]

    def agent(role, context):
        assert set(context["passages"]) == {"problem", "fresh"}
        return proposal() | {"route": "web"}

    output = discover(intake(REQUEST), rows, agent, {}, 2)
    assert output["discovery"]["route"] == "investigation"
    assert output["discovery"]["unavailable"] == ["old"]
    assert output["strategy"]["runtime"] is None
    forged = proposal()
    forged["observations"].append(dict(source_id="old", quote="Too late"))
    with pytest.raises(AgentError):
        discover(intake(REQUEST), rows, lambda *_: forged, {}, 2)


def test_discovery_cache_feedback_and_reopened_api(tmp_path):
    path = tmp_path / "mission.db"
    store = MissionStore(path)
    mid = store.create(REQUEST | {"max_agent_calls": 2})["id"]
    calls = []

    def agent(role, context):
        assert role == "discovery"
        calls.append(context)
        data = proposal()
        if len(calls) == 2:
            data["observations"].append(dict(source_id="note-6", quote="private feedback"))
        return data

    scheduler = Scheduler(store)
    handler = Coordinator(store, agent=agent)
    scheduler.action(mid, dict(request_id="go", action="schedule", expected_revision=1))
    first = scheduler.tick(handler)
    assert first["status"] == "waiting_for_input"
    assert first["details"]["discovery"]["owner"]["success_metric"] == REQUEST["success_metric"]
    scheduler.action(mid, dict(request_id="again", action="resume", expected_revision=3))
    assert scheduler.tick(handler)["details"]["research"]["calls"] == 0
    store.record(mid, "feedback", dict(request_id="note", expected_revision=5,
                                      source="observer", text="private feedback"))
    updated = scheduler.tick(handler)
    assert updated["revision"] == 7
    assert len(calls) == 2 and calls[1]["passages"]["note-6"] == "private feedback"
    assert scheduler.status(mid)["calls"] == 2
    scheduler.close()
    report = mission_report(store, mid)
    assert report["research"]["decision"] == "discovery"
    assert report["releases"] == [] and not (tmp_path / "products").exists()
    assert all(text not in json.dumps(report) for text in ("private feedback", "chapters", "Readers"))
    endpoint = "/missions/" + mid + "/discovery"
    with service(path) as api:
        assert api(endpoint, token="wrong")[0] == 401
        assert api(endpoint) == (200, latest_output(store, mid, "discovery"))
        assert api(endpoint)[1]["revision"] == 7


def test_bad_agent_output_pauses_without_creating_a_plan(tmp_path):
    store = MissionStore(tmp_path / "bad.db")
    mid = store.create(REQUEST | {"max_agent_calls": 1})["id"]
    scheduler = Scheduler(store)
    scheduler.action(mid, dict(request_id="go", action="schedule", expected_revision=1))
    result = scheduler.tick(Coordinator(store, agent=lambda *_: {}))
    assert result["status"] == "paused" and result["error"] == "AgentError"
    assert scheduler.status(mid)["calls"] == 1
    with pytest.raises(LookupError):
        latest_output(store, mid, "discovery")
    scheduler.close()


def test_discovery_cannot_request_a_build():
    for key in ("runtime", "benchmark", "deliverable", "public_query"):
        with pytest.raises(ValueError):
            intake(REQUEST | {key: "web"})
