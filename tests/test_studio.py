import json
import os
from pathlib import Path

import pytest

from buildstencil import adaptive, releases, studio
from buildstencil.agents import AgentError
from buildstencil.coordinator import Coordinator
from buildstencil.mission_store import MissionStore
from buildstencil.missions import intake
from buildstencil.projects import load_project
from buildstencil.releases import replay_release, verify_candidate
from buildstencil.scheduler import Scheduler
from buildstencil.workflow import ReplayError


def check(name, path, answer):
    return dict(id=name, method="GET", path=path, body_json="", status=200,
                body_contains=[], json_equals=json.dumps({"answer": answer}), json_nonempty=[])


API = {"checks": [check("start", "/first", 1), check("second", "/secret-case", 2)],
       "interface": "Expose a read-only counter API.", "journey": []}
BODY = dict(profile="studio", problem="Build a counter API", kind="api", contract=API,
            request_id="create", max_candidates_per_experiment=1, max_agent_calls=24)
TASK = dict(id="count", role="Counter designer", owns=["app.py"], brief="Implement routes.", depends_on=[])


@pytest.mark.parametrize("change", [
    {"runtime": "go"}, {"repair_limit": -1}, {"repair_limit": True}, {"kind": "android"},
    {"seed": {"../app.py": "unsafe"}}, {"seed": {"app.js": "text"}, "runtime": "python"},
    {"contract": dict(API, journey=[["click", "x"]])}, {"kind": "web"},
    {"contract": dict(API, checks=[API["checks"][0]])},
    {"contract": dict(API, checks=[API["checks"][0], dict(API["checks"][1], json_equals="")])},
])
def test_bad_studio_contracts(change):
    with pytest.raises(ValueError):
        intake(BODY | change)


@pytest.mark.parametrize("tasks", [
    [dict(TASK, depends_on=["count"])], [dict(TASK, owns=["else.py"])],
    [dict(TASK, owns=["../bad.py"])], [TASK, dict(TASK, id="other")], [],
])
def test_bad_organization(tasks):
    with pytest.raises((ValueError, AgentError)):
        studio.organize(intake(BODY), "python", "counter", 2,
                        lambda *_: dict(tasks=tasks, rationale="why"), {})


def test_auto_contract_and_runtime():
    raw = json.loads(Path("docs/examples/queue.json").read_text())
    supplied = raw.pop("contract")
    design = dict(supplied, supported=True, journey=[
        dict(action=s[0], target=s[1], value=s[2] if len(s)>2 else "") for s in supplied["journey"]])
    brief = intake(raw)
    assert studio.strategy_for(brief)["runtime"] == "flask"
    assert studio.design(brief, "flask", lambda *_: design) == studio.contract(supplied, "web")
    assert studio.design(brief, "flask", lambda *_: dict(design, supported=False)) is None


def test_reorganize_once_after_conflict():
    contexts = []
    def planner(role, context):
        contexts.append(context)
        return dict(rationale="Reorganize", tasks=[TASK] if "correction" in context
                    else [TASK, dict(TASK,id="duplicate")])
    tasks = studio.organize(intake(BODY), "python", "count", 2, planner, {}, replan=True)
    assert len(contexts) == 2 and tasks[0]["role"] == "Counter designer"
    assert "duplicate file ownership" in contexts[1]["correction"]


def exercise(tmp_path, monkeypatch, limit, repeat=False, review_failure=False):
    store = MissionStore(tmp_path / "studio.db")
    mission = store.create(dict(BODY, repair_limit=limit, seed={"app.py": "# seed", "guide.md": "preserve"}))
    runner = Scheduler(store)
    runner.action(mission["id"], dict(request_id="schedule", action="schedule", expected_revision=1))
    monkeypatch.setattr(adaptive, "ensure_runtime", lambda name: None)
    calls = []
    def agent(role, context):
        calls.append(role)
        if role in ("organizer", "scoped_builder"):
            assert "secret-case" not in json.dumps(context)
        if role == "organizer":
            assert "guide.md" in context["existing_files"]
            return dict(tasks=[TASK], rationale="Single counter task")
        if role == "scoped_builder":
            attempt = calls.count(role)
            if attempt == 1 and limit:
                raise AgentError("interrupted worker")
            if context["task"] == "repair":
                assert "Trace each endpoint" in context["brief"]
            return dict(files=[dict(path="app.py", contents="# version " + str(1 if repeat else attempt))])
        if role == "project_reviewer":
            if review_failure and calls.count(role) == 1:
                raise AgentError("project_reviewer agent timed out")
            return dict(approved=True, explanation="Test review")
        result = dict(findings=[dict(source_id="requirements", quote="counter", interpretation="Count",
                                    stance="supports")], gap="Speed unknown")
        if role == "critic":
            result["proceed"] = True
        if role == "researcher":
            result["alternatives"] = [dict(source_id="requirements", task=context["task"],
                                          intervention=v, prediction="Faster", falsifier="Slow")
                                      for v in ("explicit", "derived")]
        return result

    def verify(files, checks):
        assert files["guide.md"] == "preserve"
        return [{"id": name, "passed": name != "second" or files["app.py"] == "# version 4"}
                for name in ["startup", "start", "second"]]
    monkeypatch.setattr(releases, "verify_http_project", verify)
    reply = runner.tick(Coordinator(store, agent=agent))
    assert runner.status(mission["id"])["calls"] == len(calls)
    runner.close()
    return reply["details"], calls


def test_scoped_build_recovers_twice(tmp_path, monkeypatch):
    result, calls = exercise(tmp_path, monkeypatch, 2)
    assert result["evaluation"]["verified"] == ["A-2"]
    assert result["strategy"]["specialists"] == ["Counter designer"]
    assert result["builds"]["A-2"]["repair_round"] == 2
    assert calls.count("scoped_builder") == 4


def test_transient_reviewer_is_retried_without_rebuilding(tmp_path, monkeypatch):
    result, calls = exercise(tmp_path, monkeypatch, 2, review_failure=True)
    assert result["builds"]["A-2"]["verification_retry"] == "review_interrupted"
    assert result["evaluation"]["verified"] == ["A-2"]
    assert calls.count("scoped_builder") == 4 and calls.count("project_reviewer") == 2


@pytest.mark.parametrize(("limit", "repeat", "count"), [(0, False, 1), (1, False, 3), (3, True, 3)])
def test_repairs_stop_without_weakening_checks(tmp_path, monkeypatch, limit, repeat, count):
    result, calls = exercise(tmp_path, monkeypatch, limit, repeat)
    assert result["evaluation"]["failed"] == ["A-2"]
    assert "project_reviewer" not in calls and calls.count("scoped_builder") == count


@pytest.mark.skipif(os.getenv("BUILDSTENCIL_LIVE_SMOKE") != "1", reason="opt-in Docker")
def test_real_http_api_release():
    files = {"app.py": """from flask import Flask
app = Flask(__name__)
@app.get('/healthz')
def healthy(): return 'ok'
@app.get('/first')
def one(): return {'answer':1}
@app.get('/secret-case')
def two(): return {'answer':2}
app.run(host='0.0.0.0',port=8000)
"""}
    archive, proof = verify_candidate(files, studio.contract(API, "api"),
                                      lambda *_:dict(approved=True, explanation="Reviewed fixture"))
    assert load_project(archive)[0] == files
    assert len(replay_release(archive, proof)) == 3 and proof["observations"] == []
    with pytest.raises(ReplayError):
        replay_release(archive, proof | {"kind": "web"})


def test_tools_require_distinct_inputs_and_reserved_adapter():
    example = dict(input="a", output="A")
    body = dict(profile="studio", problem="Uppercase", kind="cli")
    with pytest.raises(ValueError, match="distinct"):
        intake(dict(body, examples=[example, example]))
    with pytest.raises(ValueError, match="reserved"):
        intake(dict(body, examples=[example, dict(input="", output="")], seed={"app.py": "pass"}))


@pytest.mark.skipif(os.getenv("BUILDSTENCIL_LIVE_SMOKE") != "1", reason="opt-in Docker")
@pytest.mark.parametrize("kind", ["cli", "library"])
def test_tool_release(kind):
    brief = intake(dict(profile="studio", kind=kind, problem="Uppercase", examples=[
        dict(input="hello", output="HELLO"), dict(input="hi\n", output="HI\n")]))
    tool = ("import sys\nsys.stdout.write(sys.stdin.read().upper())" if kind == "cli"
            else "def transform(text): return text.upper()")
    files = brief["seed"] | {"tool.py": tool}
    archive, proof = verify_candidate(files, brief["contract"],
                                      lambda *_: dict(approved=True, explanation="Reviewed fixture"))
    assert load_project(archive)[0] == files
    assert len(replay_release(archive, proof)) == 3
