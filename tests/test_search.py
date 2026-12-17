import json
from unittest.mock import MagicMock

from buildstencil import library
from buildstencil.missions import intake


def test_search_scope_and_auth(monkeypatch):
    brief = intake(dict(profile="studio", problem="private request", research_mode="provided_and_public",
                        public_sources=[dict(provider="web", query="public words", deep=True)]))
    conn = MagicMock()
    monkeypatch.setattr(library, "HTTPSConnection", conn)
    monkeypatch.delenv("BUILDSTENCIL_BRAVE_KEY", raising=False)
    assert library.collect(brief, {}, 1, lambda **kw: None)[0]["error"]
    conn.return_value.request.assert_not_called()
    monkeypatch.setenv("BUILDSTENCIL_BRAVE_KEY", "secret")
    response = conn.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps({"web":{"results":[
        dict(url="https://example.com/doc", title="Example", description="<b>One</b>", extra_snippets=["Two"]),
        dict(url="file:///private") ]}}).encode()
    records = library.collect(brief, {}, 1, lambda **kw: None)
    assert len(records) == 1 and records[0]["text"] == "Search excerpt: Example One Two"
    request = conn.return_value.request
    assert "private request" not in str(request.call_args)
    assert "public+words" in request.call_args.args[1]
    assert request.call_args.kwargs["headers"]["X-Subscription-Token"] == "secret"
    assert "secret" not in str(records)
    library.fetch("api.github.com", "/")
    assert "X-Subscription-Token" not in request.call_args.kwargs["headers"]
