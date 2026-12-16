import json

import pytest

from buildstencil.agents import AgentError
from buildstencil.discovery import discover
from buildstencil.library import collect
from buildstencil.missions import intake
from buildstencil.research import investigate
from tests.test_discovery import REQUEST, proposal


PUBLIC = dict(REQUEST, research_mode="provided_and_public", public_sources=[
    {"provider": "github", "query": "csv check"},
    {"provider": "crossref", "query": "data quality"},
    {"provider": "docs", "query": "https://docs.python.org/3/library/csv.html"}],
    documents=[{"title": "Private guide", "text": "local words"}])


@pytest.mark.parametrize("body", [
    dict(REQUEST, public_sources=PUBLIC["public_sources"]),
    dict(PUBLIC, public_sources=[{"provider": "docs", "query": "https://localhost/"}]),
    dict(PUBLIC, public_sources=[{"provider": "docs", "query": "https://docs.python.org@bad.org/"}]),
    dict(PUBLIC, public_sources=[{"provider": "docs", "query": "http://docs.python.org/"}]),
    dict(PUBLIC, public_sources=[{"provider": "external", "query": "query"}]),
    dict(PUBLIC, documents=[{"path": "read.me"}]),
    dict(PUBLIC, public_sources=[PUBLIC["public_sources"][0]] * 2),
    dict(PUBLIC, public_sources=[]),
    dict(PUBLIC, audit="yes"),
])
def test_bad_sources(body):
    with pytest.raises(ValueError):
        intake(body)


def test_public_refresh_and_unchanged_content():
    brief = intake(PUBLIC)
    calls, charges = [], []
    def read(host, path):
        calls.append((host, path))
        if host == "api.github.com":
            return json.dumps({"items": [{"full_name": "team/product", "description": "Description"}]})
        if host == "api.crossref.org":
            return json.dumps({"message": {"items": [{"title": ["Study"], "DOI": "10.1000/abc"}]}})
        return "<nav>skip</nav><p>page content</p><script>ignore()</script>"

    def refresh(previous, now):
        sources = collect(brief, previous, now, lambda **kw: charges.append(kw), reader=read)
        return investigate(brief["problem"], sources, now=now, previous=previous)

    first = refresh({}, 1)
    assert [s["kind"] for s in first["evidence"]] == ["document", "github", "crossref", "docs"]
    assert first["evidence"][-1]["text"] == "page content"
    assert len(charges) == len(calls) == 3 and "local words" not in str(calls)
    assert all(q == dict(calls=0, downloads=1) for q in charges)
    second = refresh(first, 1000)
    assert len(charges) == 3 and second["changed"] == []
    assert refresh(second, 86401)["changed"] == [] and len(charges) == 6


def test_unavailable_source_is_not_an_observation():
    brief = intake(PUBLIC)
    rows = collect(brief, {}, 5, lambda **kw: None, reader=lambda *_: "")
    assert all("error" in row for row in rows[1:])
    output = discover(brief, rows, lambda *_: dict(proposal(), route="process"), {}, 6)
    assert output["strategy"]["route"] == "investigation"
    assert len(output["discovery"]["unavailable"]) == 3


def test_provenance_and_audit_cache():
    brief = intake(dict(REQUEST, audit=True))
    calls = []
    audit = dict(proceed=False, objections=["Metric not measured"], next_questions=["Test when?"],
                 sources=[dict(source_id="problem",quote="forget",limitation="Small sample",relevance="direct")],
                 checks=[dict(scenario="After a day",expected="2 ideas"),
                         dict(scenario="After a month",expected="1 idea")])
    def agent(role, context):
        calls.append(role)
        return audit if role == "evidence_reviewer" else dict(proposal(), route="web")
    details = discover(brief, [], agent, {}, 1)
    assert details["discovery"]["route"] == "investigation"
    assert discover(brief, [], agent, details["research"], 2)["research"]["calls"] == 0
    assert calls == ["discovery", "evidence_reviewer"]
    audit["sources"][0]["quote"] = "unsupported"
    with pytest.raises(AgentError):
        discover(brief, [], agent, {}, 3)
