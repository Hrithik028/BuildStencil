from copy import deepcopy
import json

import pytest

from buildstencil.endurance import sample, STEP, SLOTS
from buildstencil.missions import intake
from buildstencil import operations
from buildstencil.mission_store import MissionStore
from tests.test_mission_continuity import service


def test_accelerated_week_and_lost_checkpoint(tmp_path):
    for lost in (False, True):
        folder = tmp_path / str(lost)
        now = 1700000000
        for slot in range(SLOTS):
            if not lost or slot != 7:
                result = sample(folder, lambda: now)
                if slot == 0:
                    assert sample(folder, lambda: now)["checkpoints"] == 1
            now += STEP
        assert result["status"] == ("incomplete" if lost else "passed")
        assert result["calls"] == 0 and result["checkpoints"] == SLOTS - int(lost)


def fixture():
    release = dict(version="A", digest="digest", status="verified", approved=True, checks=3,
                   kind="api", runtime="python", browser_observations=0)
    comparison = dict(source="observed", decision="select", winner="candidate", lock_digest="frozen",
                      version_digests={"candidate":"digest"}, scores={"candidate":dict(violations=0, missing=0)})
    return dict(comparisons=[comparison], releases=[release], recommendation="A")


def test_repair_lessons_require_verified_lineage_and_redact_payloads(tmp_path, monkeypatch):
    from contextlib import closing
    store = MissionStore(tmp_path / "test.db")
    mid = store.create(dict(problem="test", request_id="create"))["id"]
    report = fixture()
    monkeypatch.setattr(operations, "mission_report", lambda *_: report)
    build = dict(status="verified", digest="digest", previous_attempt=dict(
        diagnosis="contract", error="private", previous_attempt=dict(
            error="ReplayError: Independent review rejected candidate", previous_attempt=dict(diagnosis="private"))))
    with closing(store.connect()) as db, db:
        store._append(db, "checkpoint", dict(request_id="step"),
                      dict(id=mid, revision=2, details=dict(builds={"A": build})), 1)
    lessons = operations.repair_lessons(store, [mid, mid], "python")
    assert [x["category"] for x in lessons] == ["contract", "review_rejected"]
    assert lessons[0]["count"] == 1 and "private" not in str(lessons)
    assert not operations.repair_lessons(store, [mid], "node")
    report["releases"][0]["status"] = "suspended"
    assert not operations.repair_lessons(store, [mid], "python")


def test_decision_gates():
    good = fixture()
    assert operations.assess(good)["decision"] == "recommended"
    for change, expected in [({"source":"synthetic"}, "await_observations"),
                             ({"lock_digest":None}, "hold"), ({"version_digests":{}}, "hold"),
                             ({"decision":"tie"}, "collect_fresh_cases"),
                             ({"decision":"retain"}, "retain_control")]:
        report = deepcopy(good)
        report["comparisons"][0].update(change)
        assert operations.assess(report)["decision"] == expected
    for field, expected in [("missing","await_observations"), ("violations","stop_and_investigate")]:
        report = deepcopy(good)
        report["comparisons"][0]["scores"]["candidate"][field] = 1
        assert operations.assess(report)["decision"] == expected
    good["releases"][0]["status"] = "suspended"
    assert operations.assess(good)["decision"] == "hold"


def test_aggregate_is_opt_in_and_never_exports_raw_history(tmp_path, monkeypatch):
    report = fixture()
    report["private"] = "sensitive notes"
    monkeypatch.setattr(operations, "mission_report", lambda *_: report)
    assert operations.experience(None, []) == {}
    assert operations.experience(None, ["abc"]) == {"api/python":{"verified":1,"recommended":1}}
    with pytest.raises(ValueError):
        intake(dict(profile="studio",problem="Test",learn_from=["f"*32]*2))


def test_authenticated_assessment_and_no_export_without_recommendation(tmp_path):
    path = tmp_path / "test.db"
    store = MissionStore(path)
    mid = store.create(dict(request_id="start", problem="Test"))["id"]
    with service(path) as request:
        url = f"/missions/{mid}/assessment"
        assert request(url,token="wrong")[0] == 401
        assert request(url)[1]["decision"] == "await_observations"
    with pytest.raises(ValueError):
        operations.stage(store, mid, "missing", tmp_path / "stage.zip")
    assert not (tmp_path / "stage.zip").exists()


def test_challenge_is_synthetic_and_checks_integrity(monkeypatch, tmp_path):
    from buildstencil import containers, projects
    report = fixture()
    report["comparisons"] = []
    row = report["releases"][0]
    row["digest"] = operations.sha(b"test")
    report["releases"].append(dict(row, version="B"))
    checks = json.loads((operations.Path(__file__).parents[1] / "docs/examples/desk-challenge.json").read_text())
    monkeypatch.setattr(operations, "mission_report", lambda *_: report)
    monkeypatch.setattr(operations.Releases, "get", lambda *_: (b"test", {}))
    monkeypatch.setattr(projects, "load_project", lambda *_: ({}, {}))
    def run(files, cases):
        assert cases == checks
        return [dict(id="startup", passed=True)] + [dict(id=c["id"], passed=True) for c in cases]
    monkeypatch.setattr(containers, "verify_http_project", run)
    store = MissionStore(tmp_path / "challenge.db")
    result = operations.challenge(store, "id", checks)
    assert result["source"] == "synthetic"
    assert [r["passed"] for r in result["versions"]] == [True, True]
    assert operations.assess(report)["decision"] == "await_observations"
    row["digest"] = "changed"
    with pytest.raises(ValueError, match="changed"):
        operations.challenge(store, "id", checks)
