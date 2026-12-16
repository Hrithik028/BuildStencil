from base64 import b64encode
import json

import pytest

from buildstencil.library import collect
from buildstencil.missions import intake
from buildstencil.tasks import codex_builder, run_teams
from tests.test_library import PUBLIC


def test_deep_research():
    calls = []
    def read(host, path):
        calls.append((host, path))
        if path.startswith("/search/"):
            return json.dumps({"items": [{"full_name": "team/repo"}]})
        if path == "/repos/team/repo/readme":
            return json.dumps(dict(encoding="base64", content=b64encode(b"Read me").decode()))
        if host == "api.crossref.org":
            assert "abstract" in path
            return json.dumps({"message":{"items":[dict(title=["Research"], DOI="10/test", abstract="<p>Methods</p>")]}})
        return "<p>" + "a"*5000 + "</p>"
    targets = [dict(t, deep=True) for t in PUBLIC["public_sources"]]
    brief = intake(dict(PUBLIC, public_sources=targets))
    charges = []
    rows = collect(brief, {}, 1, lambda **kw: charges.append(kw), reader=read)
    assert len(charges) == len(calls) == 4
    assert rows[2]["text"] == "Read me" and "Methods" in rows[3]["text"]
    assert len(rows[4]["text"]) == 5000
    assert "local words" not in str(calls)
    assert collect(brief, {"evidence": rows}, 2, None, reader=read) == rows


@pytest.mark.parametrize("budget", [2, 3])
def test_worker_handoff(tmp_path, budget):
    seen = []
    def agent(role, context):
        seen.append(context)
        if role == "lead_builder":
            return dict(files=[], specialist="Python implementation specialist")
        assert role == "scoped_builder"
        assert "specialist" in context["feedback"]
        return dict(files=[dict(path="app.py", contents="pass")])
    result = run_teams(tmp_path, {"a":[dict(id="write", owns=["app.py"])]},
                       lambda ctx: codex_builder(ctx, agent=agent, delegate=True),
                       max_calls=budget, max_attempts=2, reserve_calls=1)["a"]
    assert len(seen) == budget - 1
    if budget == 3:
        assert result["status"] == "ready"
        assert [h["status"] for h in result["history"]] == ["delegated", "integrated"]
        assert seen[0]["lease"] != seen[1]["lease"]
        assert seen[0]["owns"] == seen[1]["owns"]
    else:
        assert result["status"] == "failed"
