"""Offline contracts and opt-in real Git, Docker and browser release verification."""
import io
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from buildstencil.agents import AgentError
from buildstencil.containers import DOCKERFILE, RUN_OPTIONS, ensure_runtime
from buildstencil.projects import checks_passed, load_project, package_project, replay_project, validate_files
from buildstencil.releases import replay_release, verify_candidate
from buildstencil.runtimes import FLASK_IMAGE, NODE_IMAGE, detect_runtime, runtime_dockerfile, runtime_prompt
from buildstencil.tasks import run_teams
from buildstencil.workflow import ReplayError
from buildstencil.worktrees import validate_snapshot


PAGE = """<!doctype html>
<html lang="en"><title>Reverse text</title>
<label>Input<textarea id="rows"></textarea></label>
<button id="submit">Reverse</button><output id="result"></output>
<script>
document.querySelector('#submit').onclick = async () => {
  const response = await fetch('/solve', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({input: document.querySelector('#rows').value})
  });
  document.querySelector('#result').textContent = (await response.json()).result;
};
</script></html>"""

NODE = {
    "index.html": PAGE,
    "logic.js": "module.exports = input => [...input].reverse().join('');",
    "app.js": """const http = require('node:http'), fs = require('node:fs');
const solve = require('./logic.js');
http.createServer(async (request, response) => {
  if (request.url === '/') {
    response.setHeader('content-type', 'text/html');
    return response.end(fs.readFileSync('index.html'));
  }
  response.setHeader('content-type', 'application/json');
  if (request.url === '/healthz') return response.end('{}');
  if (request.method !== 'POST' || request.url !== '/solve') {
    response.statusCode = 404; return response.end('{}');
  }
  const chunks = [];
  for await (const buf of request) chunks.push(buf);
  let input;
  try { input = JSON.parse(Buffer.concat(chunks)).input; } catch {}
  if (typeof input !== 'string' || !input.trim()) {
    response.statusCode = 400; return response.end('{"error":"empty"}');
  }
  response.end(JSON.stringify({result: solve(input)}));
}).listen(8000,'0.0.0.0');""",
}

FLASK = {
    "index.html": PAGE,
    "logic.py": "def solve(value): return value[::-1]",
    "app.py": """from flask import Flask, request
from pathlib import Path
from logic import solve

app = Flask(__name__)

@app.get("/")
def home():
    return Path("index.html").read_text(encoding="utf-8")

@app.get("/healthz")
def health():
    return {"ok": True}

@app.post("/solve")
def compute():
    payload = request.get_json(silent=True)
    value = payload.get("input") if isinstance(payload, dict) else None
    if not isinstance(value, str) or not value.strip():
        return {"error": "empty"}, 400
    return {"result": solve(value)}

app.run(host="0.0.0.0", port=8000, debug=False, use_reloader=False)
""",
}


def check(identifier, input_text, expected, status=200):
    return {
        "id": identifier, "path": "/solve", "method": "POST", "status": status,
        "body_json": json.dumps({"input": input_text}), "body_contains": [],
        "json_nonempty": [], "json_equals": json.dumps(expected),
    }


CHECKS = [
    check("reverse", "apple", {"result": "elppa"}),
    check("blank", "   ", {"error": "empty"}, 400),
    check("unicode", "ab💡é", {"result": "é💡ba"}),
]
CONTRACT = {
    "checks": CHECKS,
    "journey": [["fill", "rows", "seasons"], ["click", "submit"], ["expect", "result", "snosaes"]],
}


def review(files, checks, results, observations):
    assert files in (NODE, FLASK) and checks == CHECKS and checks_passed(results, checks)
    assert observations == ["snosaes"]
    return {"approved": True, "explanation": "Approved supplied test fixtures only"}


def report():
    return {"plan": {"checks": CHECKS}, "attempts": [{
        "review": {"approved": True},
        "checks": [{"id": key, "passed": True} for key in ["startup", "reverse", "blank", "unicode"]],
    }]}


def mutate(archive, change):
    with ZipFile(io.BytesIO(archive)) as src:
        items = {key: src.read(key) for key in src.namelist()}
    change(items)
    result = io.BytesIO()
    with ZipFile(result, "w") as dst:
        for key, value in items.items():
            dst.writestr(key, value)
    return result.getvalue()


@pytest.mark.parametrize(("name", "files"), [
    ("node", NODE), ("flask", FLASK),
    ("python", {"app.py": "# import flask\nprint('from flask import Flask')", "app.js": "alert(1)"}),
    ("flask", {"app.py": "import logic", "logic.py": "import flask as web"}),
])
def test_runtime_bound_to_manifest_and_canonical_dockerfile(name, files):
    assert detect_runtime(files) == name
    assert "8000" in runtime_prompt(name)
    payload = package_project(files, report())
    assert load_project(payload) == (files, report())
    with ZipFile(io.BytesIO(payload)) as archive:
        assert json.loads(archive.read("project.json"))["runtime"] == name
        assert archive.read("Dockerfile").decode() == runtime_dockerfile(name)
    assert replay_project(payload, verify=lambda f, c: report()["attempts"][0]["checks"])
    assert "USER 65534:65534" in runtime_dockerfile(name)
    assert "--read-only" in RUN_OPTIONS
    assert "--cap-drop=ALL" in RUN_OPTIONS


def test_js_worktree_partial_and_final_sources():
    assert validate_snapshot({"logic.js": "module.exports = x => x;"})
    assert validate_snapshot(NODE, complete=True) == NODE
    assert validate_snapshot({**NODE, **{f"n{i}.js": "1" for i in range(13)}})
    for entries in ([], [{"path": "app.js", "contents": "   "}],
                    [{"path": "app.js", "contents": "1"}, {"path": "../hidden.js", "contents": "1"}]):
        with pytest.raises(AgentError):
            validate_files(entries)
    with pytest.raises(ValueError):
        validate_snapshot({"logic.js": "1"}, complete=True)
    with pytest.raises(ValueError):
        runtime_dockerfile("untrusted")
    assert "sha256:" in NODE_IMAGE and NODE_IMAGE in runtime_dockerfile("node")
    assert FLASK_IMAGE in runtime_dockerfile("flask")


def test_legacy_manifest_defaults_to_original_runtime():
    files = {"app.py": "pass"}
    archive = package_project(files, report())
    old = mutate(archive, lambda d: d.update({
        "project.json": json.dumps({"format": 1, "files": list(files)}),
        "Dockerfile": DOCKERFILE,
    }))
    assert load_project(old) == (files, report())


@pytest.mark.parametrize("change", [
    lambda d: d.update({"Dockerfile": runtime_dockerfile("python")}),
    lambda d: d.update({"Dockerfile": runtime_dockerfile("node") + "RUN sleep 30"}),
    lambda d: d.update({"project.json": json.dumps({"format": 1, "files": list(NODE), "runtime": "flask"})}),
    lambda d: d.update({"project/private.js": "undisclosed"}),
])
def test_runtime_and_dockerfile_tampering_rejected_before_any_build(change):
    with pytest.raises(ReplayError):
        replay_project(mutate(package_project(NODE, report()), change),
                       verify=lambda *_: pytest.fail("Tampered archive reached the runner"))


@pytest.mark.parametrize(("name", "files"), [("node", NODE), ("flask", FLASK)])
@pytest.mark.skipif(os.getenv("BUILDSTENCIL_LIVE_SMOKE") != "1", reason="opt-in Docker and Chrome")
def test_real_runtime_archive_and_browser(tmp_path, name, files):
    ensure_runtime(name)
    plan = [
        {"id": "logic", "owns": [key for key in files if key.startswith("logic.")]},
        {"id": "web", "owns": ["index.html"]},
        {"id": "server", "owns": [key for key in files if key.startswith("app.")],
         "depends_on": ["logic", "web"]},
    ]
    result = run_teams(tmp_path, {name: plan}, lambda c: {key: files[key] for key in c["owns"]})[name]
    assert result["status"] == "ready" and result["files"] == files
    archive, evidence = verify_candidate(result["files"], CONTRACT, review)
    assert evidence["runtime"] == name
    assert len(replay_project(archive)) == 4
    assert len(replay_release(archive, evidence)) == 4
    with pytest.raises(ReplayError, match="runtime"):
        replay_release(archive, evidence | {"runtime": "python"})
    # Replays include fresh ZIP timestamps. Keep the signed-off demo fixtures immutable.
    destination = tmp_path / "exports"
    destination.mkdir(parents=True, exist_ok=True)
    (destination / f"{name}.zip").write_bytes(archive)
    (destination / f"{name}.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")
