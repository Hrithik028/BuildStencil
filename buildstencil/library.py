"""Bounded research adapters. The owner selects each public locator at intake."""
from html.parser import HTMLParser
from base64 import b64decode
from http.client import HTTPSConnection, HTTPException
import json
import os
import re
import ipaddress
import socket
from urllib.parse import urlencode, urlsplit, urljoin, urldefrag

from buildstencil.missions import text_field
from buildstencil.research import digest


DOC_HOSTS = {"docs.python.org", "developer.mozilla.org", "nodejs.org", "docs.github.com",
             "flask.palletsprojects.com", "www.sqlite.org", "www.w3.org"}


def _target(provider, query):
    if provider == "page":
        url = urlsplit(query)
        approved = os.getenv("BUILDSTENCIL_PUBLIC_PAGES", "").split()
        if (query in approved and url.scheme == "https" and url.netloc == url.hostname
                and url.hostname != "api.search.brave.com" and not url.query and not url.fragment
                and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}", url.netloc)
                and re.fullmatch(r"/[A-Za-z0-9_./~-]*", url.path) and not url.path.startswith("//")):
            return url.netloc, url.path
        raise ValueError("Page must match an approved public HTTPS URL")
    if provider == "web":
        return "api.search.brave.com", "/res/v1/web/search?" + urlencode({"q": query, "count": 3})
    if provider == "github":
        return "api.github.com", "/search/repositories?" + urlencode({"q": query, "per_page": 3})
    if provider == "crossref":
        return "api.crossref.org", "/works?" + urlencode({
            "query.title": query, "rows": 3, "select": "title,DOI,publisher,issued"})
    if provider == "docs":
        url = urlsplit(query)
        if (url.scheme == "https" and url.netloc in DOC_HOSTS and not url.query and not url.fragment
                and re.fullmatch(r"/[A-Za-z0-9_./~-]*", url.path) and not url.path.startswith("//")):
            return url.netloc, url.path
    raise ValueError("Choose web, github, crossref, docs or page")


def validate_sources(body, public):
    docs, targets = body.get("documents", []), body.get("public_sources", [])
    if not isinstance(docs, list) or len(docs) > 6 or not isinstance(targets, list) or len(targets) > 4:
        raise ValueError("Use at most six excerpts and four public sources")
    if targets and not public:
        raise ValueError("Opt into public research to use public sources")
    for row in docs:
        if not isinstance(row, dict) or set(row) != {"title", "text"}:
            raise ValueError("Supply a document title and plain text excerpt")
        text_field(row["title"], "title", 180)
        text_field(row["text"], "text", 8000)
    for row in targets:
        if (not isinstance(row, dict) or set(row) - {"provider", "query", "deep"}
                or not {"provider", "query"} <= row.keys() or type(row.get("deep", False)) is not bool):
            raise ValueError("Supply a provider and query")
        _target(row["provider"], text_field(row["query"], "query", 240))
    if len({digest(r) for r in targets}) != len(targets):
        raise ValueError("Duplicate public source")
    return {k: v for k, v in (("documents", docs), ("public_sources", targets)) if v}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.text = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and not self.skip and len(self.links) < 100:
            href = dict(attrs).get("href")
            if href and len(href) <= 240:
                self.links.append(href)
        if tag in ("style", "script", "nav", "footer", "svg"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("style", "script", "nav", "footer", "svg"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.text.append(data)


def read_page(host, path):
    # Pin the validated peer while retaining the hostname for TLS and HTTP.
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global
                            or ipaddress.ip_address(a[4][0]).is_multicast for a in addresses):
        raise ValueError("Expected public addresses")
    peer = addresses[0][4][0]
    connection = HTTPSConnection(host, timeout=8)
    connection._create_connection = lambda addr, timeout, source: socket.create_connection(
        (peer, 443), timeout, source)
    try:
        connection.request("GET", path, headers={"User-Agent": "BuildStencil/1.0"})
        response = connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "text/html":
            raise ValueError("Expected HTML without redirects")
        data = response.read(1048577)
        if len(data) > 1048576:
            raise ValueError("Page too large")
        return data.decode("utf8")
    finally:
        connection.close()


def fetch(host, path):
    connection = HTTPSConnection(host, timeout=8)
    try:
        headers = {"User-Agent": "BuildStencil/1.0 (research preview)"}
        if host == "api.search.brave.com":
            token = os.getenv("BUILDSTENCIL_BRAVE_KEY")
            if not token:
                raise ValueError("No web search credential configured")
            headers.update({"X-Subscription-Token": token, "Accept": "application/json"})
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Unexpected HTTP status")
        data = response.read(1_048_577)
        if len(data) > 1_048_576:
            raise ValueError("Source exceeds one MiB")
        return data.decode("utf-8")
    finally:
        connection.close()


def _extract(provider, query, raw, deep=False):
    if provider == "web":
        for item in json.loads(raw)["web"]["results"][:3]:
            url = item["url"]
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or len(url) > 2048 or any(c.isspace() for c in url)):
                continue
            page = _Page()
            parts = [item["title"], item["description"]]
            if deep:
                parts.extend(item.get("extra_snippets", [])[:5])
            page.feed(" ".join(parts))
            yield url, "Search excerpt: " + " ".join(" ".join(page.text).split())[:4000]
    elif provider in ("docs", "page"):
        page = _Page()
        page.feed(raw)
        yield query, " ".join(" ".join(page.text).split())[:32000 if deep else 4000]
    elif provider == "github":
        for item in json.loads(raw)["items"][:3]:
            name = item["full_name"]
            if (not re.fullmatch(r"[\w.-]+/[\w.-]+", name)
                    or any(part in (".", "..") for part in name.split("/"))):
                raise ValueError("Malformed repository identifier")
            yield "https://github.com/" + name, f"{name} — {item.get('description') or ''}"[:1200]
    else:
        for item in json.loads(raw)["message"]["items"][:3]:
            title = item["title"][0]
            doi = text_field(item["DOI"], "DOI", 300)
            text = f"{title} ({item.get('publisher', '')})"[:1200]
            if deep and item.get("abstract"):
                page = _Page()
                page.feed(item["abstract"])
                text += " " + " ".join(page.text)
            yield "https://doi.org/" + doi, text[:32000]


def collect(brief, previous, now, reserve, *, reader=None):
    records = [{"id": f"document-{n}", "kind": "document", "text": row["text"],
                "origin": "document-" + str(n), "locator": row["title"]}
               for n, row in enumerate(brief.get("documents", []))]
    for target in brief.get("public_sources", []):
        provider, query = target["provider"], target["query"]
        prefix = "ref-" + digest(target)[:16] + "-"
        cached = [r for r in previous.get("evidence", []) if r["id"].startswith(prefix)]
        if provider == "page":
            for row in cached:
                if row.get("status") != "failed" and row.get("origin"):
                    _target("page", row["origin"])
        if cached and all(now < r["observed_at"] + brief["limits"]["cadence_hours"] * 3600 for r in cached):
            records.extend(cached)
            continue
        if brief["research_mode"] != "provided_and_public":
            raise ValueError("Missing public research authorization")
        host, path = _target(provider, query)
        deep = target.get("deep", False)
        if deep and provider == "crossref":
            path += "%2Cabstract"
        if deep and provider == "web":
            path += "&extra_snippets=true"
        reserve(calls=0, downloads=1)
        base = {"kind": provider, "visibility": "public", "observed_at": now}
        try:
            read = reader or (read_page if provider == "page" else fetch)
            raw = read(host, path)
            hits = list(_extract(provider, query, raw, deep))
            if provider == "page" and deep:
                page = _Page()
                page.feed(raw)
                for href in page.links:
                    try:
                        link = urldefrag(urljoin(query, href)).url
                        linked_host, linked_path = _target("page", link)
                    except ValueError:
                        continue
                    if linked_host == host and link != query:
                        reserve(calls=0, downloads=1)
                        hits.extend(_extract("page", link, read(host, linked_path), True))
                        break
            if not hits or not all(text.strip() for _, text in hits):
                raise ValueError("No usable results")
            records.extend(dict(base, id=prefix + str(i), text=text, origin=url, locator=url)
                           for i, (url, text) in enumerate(hits))
            if deep and provider == "github":
                reserve(calls=0, downloads=1)
                repo = hits[0][0].removeprefix("https://github.com/")
                route = "/repos/" + repo + "/readme"
                data = json.loads((reader or fetch)(host, route))
                if data["encoding"] != "base64":
                    raise ValueError("Unsupported README")
                text = b64decode("".join(data["content"].split()), validate=True).decode()[:32000]
                if not text.strip():
                    raise ValueError("Empty README")
                url = "https://" + host + route
                records.append(dict(base, id=prefix + "readme", text=text, origin=url, locator=url))
        except (OSError, HTTPException, ValueError, TypeError, IndexError, KeyError, AttributeError, RecursionError):
            records.append(dict(base, id=prefix + "error", error="Public source unavailable"))
    return records
