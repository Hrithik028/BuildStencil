"""Bounded, replayable research. No network or model calls by default.

Pass only approved public queries to public_search. The caller persists the full
report privately as previous and exports a redacted summary to other audiences.
"""

import hashlib
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPSConnection, HTTPException
from urllib.parse import urlencode

from buildstencil.agents import AgentError, validate_response


def digest(value):
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _wiki(parameters, timeout):
    # Fixed provider and no redirects. No cookies, authorization or local documents.
    conn = HTTPSConnection("en.wikipedia.org", timeout=timeout)
    try:
        conn.request("GET", "/w/api.php?" + urlencode({
            "action": "query", "format": "json", "formatversion": "2", **parameters,
        }), headers={"User-Agent": "BuildStencil/0.5 (local product research)"})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"Provider returned HTTP {response.status}")
        body = response.read(262145)
        if len(body) > 262144:
            raise ValueError("Provider exceeded response limit")
        return json.loads(body)["query"]
    finally:
        conn.close()


def public_search(query, *, enabled=False, limit=3, timeout=6, provider=_wiki):
    """Opt in per public query. One search and at most limit article reads."""
    if enabled is not True:
        raise PermissionError("Public research requires explicit opt-in")
    if (not isinstance(query, str) or not query.strip() or len(query) > 160
            or type(limit) is not int or not 1 <= limit <= 8
            or type(timeout) not in (int, float) or not 0 < timeout <= 15):
        raise ValueError("Invalid public search bounds")
    errors = (OSError, HTTPException, KeyError, IndexError, ValueError, TypeError, AttributeError)
    try:
        hits = provider({"list": "search", "srsearch": query, "srlimit": limit}, timeout)["search"]
        if not isinstance(hits, list) or not hits:
            raise ValueError("No provider results")
    except errors as exc:
        return [{"id": "search-" + digest(query)[:12], "kind": "public", "error": str(exc)[:200]}]
    records = []
    for hit in hits[:limit]:
        try:
            page = str(int(hit["pageid"]))
            origin = "https://en.wikipedia.org/?curid=" + page
            entry = {"id": "wiki-" + page, "kind": "public", "origin": origin,
                     "locator": origin, "visibility": "public"}
            result = provider({"pageids": page, "prop": "extracts", "explaintext": 1,
                               "exintro": 1, "exchars": 1000}, timeout)["pages"][0]
            if str(result["pageid"]) != page or not result["extract"].strip():
                raise ValueError("Article missing or mismatched")
            entry["text"] = result["extract"][:1000]
        except errors as exc:
            entry = {"id": "failed-" + digest(hit)[:12], "kind": "public",
                     "locator": str(hit.get("pageid", "")) if isinstance(hit, dict) else "",
                     "error": str(exc)[:200]}
        records.append(entry)
    return records


def _time(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Time must be a finite epoch timestamp")
    return value


def _corpus(sources, now, cap):
    if not isinstance(sources, list) or type(cap) is not int or not 1 <= cap <= 64 or len(sources) > cap:
        raise ValueError("Source allowance exceeded")
    items, seen = [], set()
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("Invalid source")
        text = source.get("text", "")
        if not text and isinstance(source.get("rows"), list):
            text = json.dumps(source["rows"], allow_nan=False)
        if not isinstance(text, str) or len(text) > 32768:
            raise ValueError("Source needs at most 32768 text characters")
        sha = digest(text)
        key = source.get("id", "src-" + sha[:16])
        if not isinstance(key, str) or not key.strip() or len(key) > 128:
            raise ValueError("Source IDs must be unique")
        if key in seen:
            if "id" not in source:
                continue
            raise ValueError("Source IDs must be unique")
        seen.add(key)
        origin = source.get("origin", source.get("locator", key))
        visibility = source.get("visibility", "private")
        if not isinstance(origin, str) or not origin or visibility not in ("private", "public"):
            raise ValueError("Invalid source origin or visibility")
        expiry = source.get("expires_at")
        status = "available"
        if source.get("error") or not text.strip():
            status = "failed"
        elif expiry is not None and _time(expiry) <= now:
            status = "expired"
        items.append({
            "id": key, "origin": origin, "locator": source.get("locator", key),
            "kind": source.get("kind", source.get("type", "provided")), "visibility": visibility,
            "critical": bool(source.get("critical")), "digest": sha, "status": status,
            "text": text, "error": source.get("error"), "expires_at": expiry,
            "observed_at": source.get("observed_at"), "retrieved_at": now,
        })
    originals, contents = {}, {}
    for item in sorted(items, key=lambda row: (not row["critical"], row["origin"] == row["id"], row["id"])):
        if item["status"] != "available":
            continue
        same = originals.get(item["origin"]) or contents.get(item["digest"])
        if same:
            item.update(status="duplicate", original_id=same)
        originals[item["origin"]] = contents[item["digest"]] = same or item["id"]
    return items


def _agent_analysis(agent, problem, active, parallel=2, retry=False):
    # Each worker sees citations as plain text, without tools or write access.
    calls = []

    def attempt(role, context):
        calls.append(role)
        output = validate_response(role, agent(role, context))
        for finding in output["findings"]:
            if finding["source_id"] not in active or finding["quote"] not in active[finding["source_id"]]:
                raise AgentError("Unretrieved source or unsupported quote")
        if role == "researcher":
            cited = {x["source_id"] for x in output["findings"]}
            for proposal in output["alternatives"]:
                if proposal["task"] != problem or proposal["source_id"] not in cited:
                    raise AgentError("A proposal changed the task or lacks cited evidence")
        return output

    def run(role, extra=None):
        context = {"task": problem, "passages": dict(active), **(extra or {})}
        try:
            return attempt(role, context)
        except AgentError:
            if not retry:
                raise
            return attempt(role, dict(context, correction="Retry once. Copy the exact task and quote only exact source passages."))

    with ThreadPoolExecutor(max_workers=min(2, parallel)) as pool:
        analyst, researcher = pool.map(run, ["analyst", "researcher"])
    critic = run("critic", {"analyst": analyst, "researcher": researcher})
    findings = [dict(item, role=role, kind="interpretation")
                for role, report in (("analyst", analyst), ("researcher", researcher), ("critic", critic))
                for item in report["findings"]]
    return (findings, [role["gap"] for role in (analyst, researcher, critic)],
            researcher["alternatives"], critic["proceed"], len(calls))


def investigate(problem, sources, *, agent=None, now=None, previous=None, cap=32, parallel=2, retry=False):
    """Inspect a full source snapshot. Unchanged inputs reuse the earlier synthesis."""
    from buildstencil.planning import select_alternatives

    if not isinstance(problem, str) or not problem.strip() or len(problem) > 4096:
        raise ValueError("State one problem")
    now = _time(time.time() if now is None else now)
    evidence = _corpus(sources, now, cap)
    fingerprints = {row["id"]: digest({k: v for k, v in row.items() if k != "retrieved_at"
                                      and not (k == "observed_at" and row["id"].startswith("ref-"))})
                    for row in evidence}
    key = digest([problem, fingerprints, cap, agent is not None])
    previous = previous or {}
    if previous.get("input_digest") == key:
        return {**previous, "evidence": evidence, "affected": [], "changed": [], "calls": 0}
    previous_hashes = previous.get("fingerprints", {})
    changed = {k for k in fingerprints.keys() | previous_hashes.keys()
               if fingerprints.get(k) != previous_hashes.get(k)}
    active = {r["id"]: r["text"] for r in evidence if r["status"] == "available"}
    claims = [{"source_id": k, "quote": v[:300], "kind": "observation"} for k, v in active.items()]
    gaps, proposals, proceed, calls = [], None, True, 0
    if agent and active:
        extra, gaps, proposals, proceed, calls = _agent_analysis(agent, problem, active, parallel, retry)
        claims.extend(extra)
    report = select_alternatives(problem, evidence, proposals, proceed)
    old = {h["arm"]: h for h in previous.get("hypotheses", []) if h["arm"]}
    new = {h["arm"]: h for h in report["hypotheses"] if h["arm"]}
    affected = sorted(a for a in (old.keys() | new.keys()) - {"manual"}
                      if old.get(a) != new.get(a) or changed.intersection(new[a]["sources"])
                      or previous.get("decision") != report["decision"])
    return {
        **report, "problem": problem, "input_digest": key, "fingerprints": fingerprints,
        "digest": digest([key, claims, report]), "evidence": evidence, "claims": claims,
        "questions": [{"decision": "select_intervention", "question": problem,
                       "disconfirm": "Could the current workaround or a different bottleneck explain this?",
                       "permitted_sources": sorted(active), "cap": cap}],
        "gaps": gaps + report["gaps"], "changed": sorted(changed),
        "affected": affected, "calls": calls,
    }
