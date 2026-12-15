import io
import json
from zipfile import ZipFile

import pytest

from buildstencil.agents import AgentError
from buildstencil.containers import DOCKERFILE
from buildstencil.projects import run_project, validate_checks, validate_files


CHECKS = [
    {
        "id": "reply", "method": "POST", "path": "/chat",
        "body_json": '{"message":"hello"}', "status": 200,
        "body_contains": [], "json_equals": "", "json_nonempty": ["reply"],
    },
    {
        "id": "missing-message", "method": "POST", "path": "/chat",
        "body_json": "{}", "status": 400,
        "body_contains": [], "json_equals": "", "json_nonempty": ["error"],
    },
]


def test_project_freezes_checks_and_retries_before_packaging() -> None:
    calls = []
    good_results = [
        {"id": "startup", "passed": True, "status": 200},
        {"id": "reply", "passed": True, "status": 200},
        {"id": "missing-message", "passed": True, "status": 400},
    ]
    bad_results = [*good_results[:2], {"id": "missing-message", "passed": False, "status": 200}]

    def agent(role: str, context: dict) -> dict:
        calls.append(role)
        if role == "project_planner":
            return {"in_scope": True, "explanation": "Chat API", "checks": CHECKS}
        assert context["checks"] == CHECKS
        if role == "project_reviewer":
            assert context["results"] == good_results
            return {"approved": True, "explanation": "Required behavior passed"}
        if context["feedback"] is None:
            return {"files": [{"path": "app.py", "contents": "# first attempt"}]}
        assert context["feedback"] == {"failed_checks": [bad_results[-1]]}
        return {"files": [{"path": "app.py", "contents": "# repaired attempt"}]}

    def verify(files: dict[str, str], checks: list[dict]) -> list[dict]:
        assert checks == CHECKS
        return bad_results if files["app.py"] == "# first attempt" else good_results

    status, report, artifact = run_project("Build a chatbot", agent, prepare=lambda: None, verify=verify)
    assert status == "ready"
    assert calls == ["project_planner", "project_builder", "project_builder", "project_reviewer"]
    assert report["attempts"][0]["checks"] == bad_results
    with ZipFile(io.BytesIO(artifact)) as archive:
        assert archive.read("Dockerfile").decode() == DOCKERFILE
        assert archive.read("project/app.py") == b"# repaired attempt"
        assert json.loads(archive.read("report.json")) == report


@pytest.mark.parametrize("path", ["../app.py", "c:/app.py", "aux/app.py", "app.py/x.py"])
def test_unsafe_or_conflicting_project_paths_are_rejected(path: str) -> None:
    with pytest.raises(AgentError, match="paths"):
        validate_files([{"path": path, "contents": "pass"}])


def test_acceptance_requires_distinct_behavior_beyond_health() -> None:
    with pytest.raises(AgentError, match="distinct requests"):
        validate_checks([CHECKS[0], {**CHECKS[0], "id": "duplicate-brief"}])
