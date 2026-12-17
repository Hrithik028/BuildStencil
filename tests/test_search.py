import json
import pytest
from unittest.mock import MagicMock

from buildstencil import library
from buildstencil.missions import intake


def test_public_page_follows_only_one_approved_same_host_link(monkeypatch):
    url = "https://example.org/start"
    monkeypatch.setenv("BUILDSTENCIL_PUBLIC_PAGES",
                       url + " https://example.org/b https://example.org/c https://elsewhere.org/a")
    brief = intake(dict(profile="studio", problem="Private", research_mode="provided_and_public",
                        public_sources=[dict(provider="page", query=url, deep=True)]))
    calls = []
    def read(host, path):
        calls.append((host, path))
        return ('<a href="https://elsewhere.org/a">other</a><a href="/unknown">skip</a>'
                '<a href="/b#intro">follow</a><a href="/c">later</a>' if path == "/start" else "detail")
    charges = []
    records = library.collect(brief, {}, 1, lambda **kw: charges.append(kw), reader=read)
    assert calls == [("example.org", "/start"), ("example.org", "/b")]
    assert len(charges) == 2 and records[-1]["text"] == "detail"
    monkeypatch.setenv("BUILDSTENCIL_PUBLIC_PAGES", url)
    with pytest.raises(ValueError):
        library.collect(brief, {"evidence":records}, 2, None, reader=read)


@pytest.mark.parametrize("address", ["127.0.0.1", "192.168.0.2", "169.254.169.254", "::1", "ff02::1"])
def test_nonpublic_peers_never_connect(monkeypatch, address):
    monkeypatch.setattr(library.socket, "getaddrinfo", lambda *a, **kw: [(0,0,0,0,(address,443))])
    with pytest.raises(ValueError):
        library.read_page("example.org", "/")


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
