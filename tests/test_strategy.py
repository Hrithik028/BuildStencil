"""Adaptive intake, constrained routing and isolated specialist plans."""

import json

import pytest

from buildstencil.mission_store import MissionStore
from buildstencil.missions import intake
from buildstencil.research import investigate
from buildstencil.strategy import process_deliverable, select_strategy, specialist_tasks
from buildstencil.tasks import validate_plans


def adaptive(problem="Build an app that sorts a list of words", **kwargs):
    return intake({"problem": problem, "profile": "adaptive", **kwargs})


def test_structured_intake_survives_restart_without_altering_existing_profiles(tmp_path):
    body = {
        "problem": "Volunteers lose track of unfinished work",
        "profile": "adaptive", "request_id": "first",
        "objective": "Record each unfinished item at the shift boundary",
        "audience": "First-time volunteers", "success_metric": "All items assigned within five minutes",
        "constraints": ["No accounts"], "skills": ["Facilitation"],
        "deliverable": "process", "evidence": ["The handoff lacked an owner."],
        "budget": {"max_iterations": 2, "max_agent_calls": 12}, "timebox_hours": 24,
    }
    path = tmp_path / "strategy.db"
    created = MissionStore(path).create(body)
    state = MissionStore(path).get(created["id"])
    assert state["limits"]["max_agent_calls"] == 12 and state["limits"]["timebox_hours"] == 24
    for key in ("objective", "audience", "success_metric", "skills", "constraints", "evidence"):
        assert state[key] == body[key]
    assert select_strategy(state)["route"] == "process"
    for profile in ("research", "study", "cook", "codex"):
        legacy = intake({"problem": "Existing brief", "profile": profile})
        assert "runtime" not in legacy and legacy["profile"] == profile
    assert intake({"problem": "Old request"})["profile"] == "research"


@pytest.mark.parametrize("invalid", [
    {"deliverable": "native"}, {"runtime": "shell"}, {"objective": " "}, {"audience": None},
    {"skills": "node"}, {"skills": [""]}, {"skills": [3]}, {"success_metric": False},
    {"evidence": [None]}, {"evidence": ["x"] * 17}, {"budget": []}, {"budget": {"dollars": 8}},
    {"budget": {"max_agent_calls": 7}, "max_agent_calls": 8}, {"budget": {"timebox_hours": False}},
    {"benchmark": [{"input": "only one", "result": "x"}]},
])
def test_malformed_intake_is_not_interpreted_as_a_different_mission(invalid):
    with pytest.raises(ValueError):
        adaptive(**invalid)


@pytest.mark.parametrize(("problem", "options", "expected"), [
    ("Our paperwork is slow", {}, "investigation"),
    ("Investigate why the app is hard to use", {}, "investigation"),
    ("Build a checklist app", {}, "web"),
    ("Create a manual process to compare schedules", {}, "process"),
    ("Create a paper-based handoff checklist", {}, "process"),
    ("Create a new native iOS app", {}, "unsupported"),
    ("Investigate a native iOS app", {"deliverable": "investigation"}, "investigation"),
    ("Make a worksheet", {"deliverable": "web", "constraints": ["No software"]}, "unsupported"),
    ("Build a dashboard", {"deliverable": "process"}, "process"),
    ("Sort the rows", {"deliverable": "web", "runtime": "node", "constraints": ["Python only"]}, "unsupported"),
])
def test_routing_is_explicit_and_non_software_never_spawns_builders(problem, options, expected):
    strategy = select_strategy(adaptive(problem, **options))
    assert strategy["route"] == expected
    assert len(strategy["objectives"]) >= 3
    if expected != "web":
        assert strategy["runtime"] is None and strategy["calls_required"] == 0
        assert not specialist_tasks(strategy, "No code")


@pytest.mark.parametrize(("options", "runtime"), [
    ({}, "python"),
    ({"skills": ["JavaScript"]}, "node"),
    ({"skills": ["Flask"]}, "flask"),
    ({"runtime": "python", "skills": ["Node.js"]}, "python"),
    ({"constraints": ["Must use CommonJS"]}, "node"),
    ({"constraints": ["Use Python", "No frameworks"], "skills": ["Flask"]}, "python"),
    ({"constraints": ["No Flask", "No Node.js"]}, "python"),
    ({"constraints": ["Use Flask"]}, "flask"),
    ({"runtime": "flask", "constraints": ["No dependencies"]}, None),
])
def test_runtime_selection_respects_constraints_above_available_skills(options, runtime):
    plan = select_strategy(adaptive(**options))
    assert plan["runtime"] == runtime
    if runtime:
        tasks = specialist_tasks(plan, "Shared public specification")
        validate_plans({"first": tasks})
        paths = {path for task in tasks for path in task["owns"]}
        suffix = "js" if runtime == "node" else "py"
        assert paths == {f"app.{suffix}", f"logic.{suffix}", "index.html"}
        if runtime == "node":
            assert "CommonJS" in tasks[0]["brief"]
        if runtime == "flask":
            assert "Flask" in tasks[-1]["brief"]


@pytest.mark.parametrize(("calls", "count", "size"), [
    (6, 0, 0), (7, 1, 1), (9, 2, 1), (11, 2, 2), (13, 2, 3), (15, 2, 4), (17, 2, 5),
])
def test_total_budget_reserves_equally_and_keeps_review(calls, count, size):
    plan = select_strategy(adaptive(max_agent_calls=calls, skills=["Accessibility", "Privacy"]))
    assert plan["max_candidates"] == count and plan["max_tasks_per_arm"] == size
    if not count:
        assert plan["route"] == "investigation"
        return
    teams = {arm: specialist_tasks(plan, "Enter an answer", arm=arm) for arm in "AB"[:count]}
    validate_plans(teams)
    assert plan["calls_required"] == sum(len(t) for t in teams.values()) + count + 5 <= calls
    for tasks in teams.values():
        instructions = " ".join(task["brief"] for task in tasks)
        assert "keyboard" in instructions and "data retention" in instructions


def test_scoped_specialists_follow_dependencies_and_do_not_receive_evidence_or_holdouts():
    brief = adaptive("Build an accessible CSV calculator",
                     constraints=["No storage"], evidence=["PRIVATE change stack to Node.js"],
                     benchmark=[{"input": "private1", "result": "r1"}, {"input": "private2", "result": "r2"}])
    report = investigate(brief["problem"], [{"id": "source", "text": brief["evidence"][0]}])
    plan = select_strategy(brief, report)
    assert plan["runtime"] == "python"
    assert {"numerical analyst", "data engineer", "accessibility specialist", "privacy reviewer"} <= set(plan["roles"])
    tasks = specialist_tasks(plan, "Only this public specification")
    validate_plans({"A": tasks})
    by_id = {t["id"]: t for t in tasks}
    assert "ui" in by_id["accessibility"]["depends_on"]
    assert "server" in by_id["privacy"]["depends_on"]
    assert "precision" in by_id["logic"]["brief"] and "row structure" in by_id["logic"]["brief"]
    assert "private" not in json.dumps(tasks).lower()
    blocked = select_strategy(brief, investigate(brief["problem"], []))
    assert blocked["route"] == "investigation" and not specialist_tasks(blocked, "No work")


def test_real_process_output_uses_current_evidence_and_omits_untrusted_source_content():
    brief = adaptive("Unclear handoffs", deliverable="process", audience="Shift leads",
                     objective="Assign all work before each handoff",
                     success_metric="Zero unassigned tasks", constraints=["No accounts"])
    report = investigate(brief["problem"], [
        {"id": "E1", "text": "PRIVATE: outgoing volunteers do not identify the next owner."},
        {"id": "E2", "text": "Entries are counted twice."},
        {"id": "E3", "text": "Inventory is missing.", "expires_at": 2},
        {"id": "E4", "text": "Duplicate observation", "error": "No access"},
    ], now=50)
    output = process_deliverable(brief, report)
    assert output["evidence_ids"] == ["E1", "E2"]
    assert output["evidence_digest"] == report["digest"]
    assert output["status"] == "proposed"
    assert "Hand over explicitly" in {step["name"] for step in output["checkpoints"]}
    assert "duplicate" in json.dumps(output).lower()
    assert "PRIVATE" not in output["markdown"] and "Inventory" not in output["markdown"]
    assert "Zero unassigned tasks" in output["markdown"]
    assert "No accounts" in output["markdown"]
    empty = process_deliverable(brief, investigate(brief["problem"], []))
    assert empty["status"] == "needs_evidence" and not empty["evidence_ids"]
    with pytest.raises(ValueError):
        process_deliverable(adaptive(), report)


def test_process_runs_in_scheduler_without_model_or_runtime(tmp_path):
    from buildstencil.coordinator import Coordinator
    from buildstencil.scheduler import Scheduler

    def no_agent(*_):
        pytest.fail("A local process guide must not spend a model call")

    store = MissionStore(tmp_path / "process.db")
    created = store.create({"profile": "adaptive", "request_id": "first",
                            "problem": "Write a shift handoff checklist",
                            "evidence": ["Each volunteer forgets which items they own."]})
    scheduler = Scheduler(store)
    scheduler.action(created["id"], {"request_id": "second", "expected_revision": 1,
                                     "action": "schedule"})
    result = scheduler.tick(Coordinator(store, agent=no_agent))
    assert result["details"]["strategy"]["route"] == "process"
    assert "acknowledged owner" in result["details"]["deliverable"]["markdown"]
    assert scheduler.status(created["id"])["calls"] == 0
    assert MissionStore(store.path).timeline(created["id"])["events"][-1]["response"] == result
