"""One leased mission step. Only an explicit schedule action enables dispatch."""
from contextlib import closing
import hashlib
import json

from buildstencil.agents import call_codex
from buildstencil.containers import ensure_runtime
from buildstencil.pilots import STUDY, contract, source
from buildstencil.planning import builder_input, freeze_plan
from buildstencil.projects import RUNTIME, load_project, validate_checks
from buildstencil.releases import Releases, verify_candidate
from buildstencil.research import investigate, public_search, digest
from buildstencil.tasks import run_teams, codex_builder
from buildstencil.worktrees import Workspace


def latest_research(store, mid):
    with closing(store.connect()) as db:
        store._mission(db, mid)
        for row in db.execute("""SELECT response FROM mission_events WHERE mission_id=?
                                 AND operation='checkpoint' ORDER BY revision DESC""", (mid,)):
            report = json.loads(row[0]).get("details", {}).get("research")
            if report:
                return report
    return {}


def _model_contract(agent, brief):
    interface = (
        'Build a single useful text transformation. POST /solve accepts {"input":"text"} '
        'and returns {"result":"text"}. Blank input returns 400. Serve index.html at GET /. '
        'Use textarea #rows, submit button #submit and visible result #result. '
        'logic.py defines solve(text) returning a string. app.py handles HTTP.'
    )
    plan = agent("project_planner", {
        "runtime": RUNTIME, "request": brief + " " + interface +
        " Supply at least three checks, two successful examples with exact result strings and an error.",
    })
    if not plan["in_scope"]:
        raise ValueError("Outside supported text-app runtime")
    checks = validate_checks(plan["checks"])
    valid = [c for c in checks if c["path"] == "/solve" and c["status"] == 200 and c["json_equals"]]
    if len(valid) < 2:
        raise ValueError("Need an independent successful challenge case")
    challenge = valid[-1]
    value = json.loads(challenge["body_json"])["input"]
    expected = json.loads(challenge["json_equals"])["result"]
    if not all(isinstance(v, str) and v.strip() for v in (value, expected)):
        raise ValueError("Malformed UI challenge")
    return {"checks": checks, "holdout_ids": [challenge["id"]], "interface": interface,
            "journey": [["fill", "rows", value], ["click", "submit"], ["expect", "result", expected]]}


class Coordinator:
    def __init__(self, store, *, agent=call_codex):
        self.store = store
        self.releases = Releases(store)
        self.agent = agent

    def __call__(self, lease):
        recovery = None
        work = self.store.path.parent / "products" / lease.mid
        capacity = None
        if self.agent is call_codex and lease.brief["profile"] in ("studio", "adaptive"):
            from buildstencil.preflight import inspect
            with closing(self.store.connect()) as db:
                row = lease.scheduler._schedule(db, lease.mid)
            capacity = inspect(lease.brief, self.store.path.parent,
                               remaining=lease.brief["limits"]["max_agent_calls"] - row["calls"],
                               disk=row["max_disk_bytes"] - row["disk_bytes"], reserve=row["review_reserve"],
                               seconds=lease.deadline - self.store.clock())
            if not capacity["ready"]:
                return dict(progress=False, waiting=True, preflight=capacity,
                            next_action="Resolve preflight blockers and resume")
            lease.check()
        if lease.brief.get("auto_recover") and (work / "stencil.json").is_file():
            from buildstencil.recovery import reconcile
            recovery = reconcile(work, lease.check)
        details = self._run(lease, work, recovery)
        if capacity:
            details["preflight"] = capacity
        if recovery and any(recovery.values()):
            details["recovery"] = recovery
        return details

    def _run(self, lease, work, recovery):
        mid, brief = lease.mid, lease.brief
        profile = brief.get("profile", "research")
        orphaned = len(list((work / "registry").glob("*.json")))
        pending = len(list((work / "trees").glob("*")))
        if (orphaned or pending) and recovery is None:
            return {"progress": False, "waiting": True, "recovery": {
                "registry_entries": orphaned, "worktrees": pending},
                "next_action": "Inspect preserved worktrees and registered paths before resuming"}
        previous = latest_research(self.store, mid)
        with closing(self.store.connect()) as db:
            notes = [dict(json.loads(row["payload"]), id=f"note-{row['revision']}")
                     for row in db.execute("""SELECT revision,payload FROM mission_events
                         WHERE mission_id=? AND operation='feedback' ORDER BY revision""", (mid,))]
            versions = {r[0] for r in db.execute("SELECT version FROM product_releases WHERE mid=?", (mid,))}
            latest = db.execute("""SELECT response FROM mission_events WHERE mission_id=?
                                   AND operation='checkpoint' ORDER BY revision DESC LIMIT 1""",
                                (mid,)).fetchone()
            prior_run = json.loads(latest[0]).get("details", {}) if latest else {}
        sources = [{"id": n["id"], "text": n["text"], "kind": n["source"]} for n in notes]
        if profile == "study":
            sources = STUDY["evidence"] + sources
        if profile == "cook":
            sources.append({"id": "recipe", "kind": "synthetic",
                            "text": "Cooks lose track of quantities when rescaling fractional portions."})
        now = self.store.clock()
        if brief.get("documents") or brief.get("public_sources"):
            from buildstencil.library import collect
            sources += collect(brief, previous, now, lease.reserve)
        refresh = brief["limits"]["cadence_hours"] * 3600
        if brief.get("public_query"):
            prior = [s for s in previous.get("evidence", []) if s["kind"] == "public"]
            if not prior or any(now >= s["retrieved_at"] + refresh for s in prior):
                lease.reserve(calls=0, downloads=4)
                prior = public_search(brief["public_query"], enabled=True)
            sources += prior

        def agent(role, context):
            lease.reserve(review=role == "project_reviewer")
            if self.agent is call_codex:
                return call_codex(role, context, on_cancel=lease.on_cancel)
            return self.agent(role, context)

        if profile == "discovery":
            from buildstencil.discovery import discover
            return discover(brief, sources, agent, previous, now)
        if profile in ("adaptive", "studio"):
            from buildstencil.adaptive import iterate
            return iterate(self, lease, work, agent, previous, sources, versions, notes, prior_run)

        report = investigate(brief["problem"], sources, previous=previous, now=self.store.clock(),
                             agent=agent if profile == "codex" else None)
        summary = {"research": report, "progress": bool(report["changed"]),
                   "next_action": report["rationale"], "waiting": not brief.get("public_query")}
        if profile == "research" or report["decision"] != "build":
            return summary
        if not report["changed"] and prior_run.get("plan"):
            # Resume verification from immutable Git snapshots. Never silently rebuild
            # the candidate after seeing a holdout or a verifier infrastructure error.
            plan = prior_run["plan"]
            retry = {}
            for arm, version in plan["policy"]["methods"].items():
                item = prior_run.get("builds", {}).get(version, {})
                if version in versions or item.get("status") != "failed" or not item.get("source_digest"):
                    continue
                builder_input(plan, arm)
                repo = Workspace(work, base_commit=item["commit"])
                tree = repo.checkout("verification", item["commit"])
                try:
                    files = tree.files.copy()
                    expected = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
                    if expected != item["source_digest"]:
                        raise ValueError("Candidate contents changed")
                    retry[arm] = dict(item, status="ready", error=None, files=files)
                finally:
                    repo.cleanup(tree)
            if retry:
                parent = self.releases.get(mid, "V1") if "V2" in plan["policy"]["methods"].values() else None
                return self._verify(lease, summary, plan, retry, parent, agent, work)
        if versions and not report["affected"] and not report["changed"]:
            return dict(summary, next_action="Await fresh feedback before another build")
        parent = None
        if profile == "study":
            if "V1" in versions and "V2" not in versions and any(
                    n.get("candidate") == "V1" and n.get("decision") == "test_partial_attendance"
                    for n in notes):
                targets = {"A": "V2"}
                parent = self.releases.get(mid, "V1")
            else:
                targets = {"A": "V1", "B": "B1"}
        elif profile == "cook":
            targets = {"A": "S1", "B": "T1"}
        else:
            targets = {arm: f"{arm}-{lease.revision}" for arm in report["briefs"]
                       if not versions or arm in report["affected"]}
            if not versions and any(s.get("status") == "failed" for s in report["evidence"]):
                return dict(summary, next_action="Resolve inaccessible evidence before building")
        targets = {arm: v for arm, v in targets.items() if v not in versions}
        if not targets:
            return dict(summary, next_action="Review new findings against existing previews")
        limits = brief["limits"]
        targets = dict(list(targets.items())[:limits["max_candidates_per_experiment"]])
        ensure_runtime()
        contracts = {arm: (_model_contract(agent, report["briefs"][arm]) if profile == "codex"
                           else contract(version)) for arm, version in targets.items()}
        plan = freeze_plan(report, {
            "control": "manual", "methods": {"manual": "current-workflow", **targets},
            "problem": brief["problem"], "evaluation": "technical preview only",
        }, contracts, budget=limits["max_agent_calls"], constraints=brief["constraints"])
        plans = {}
        for arm in targets:
            public = builder_input(plan, arm)
            tasks = public.pop("tasks")
            plans[arm] = [dict(task, brief=json.dumps(public) + " " + RUNTIME) for task in tasks]

        def build(context):
            lease.check()
            if profile == "codex":
                return codex_builder(context, agent=agent)
            files = source(targets[context["candidate"]])
            return {path: files[path] for path in context["owns"]}

        base = {}
        if parent:
            base = {"base_commit": parent[1]["commit"], "base_files": load_project(parent[0])[0]}
            plans["A"] = plans["A"][:2]
        lease.reserve(0, disk_bytes=2_000_000 * len(targets))
        results = run_teams(work, plans, build, **base,
                            max_workers=min(8, limits["max_parallel_agents"]),
                            max_calls=limits["max_agent_calls"], max_attempts=2, timeout=100,
                            reserve_calls=plan["review_reserved"], cancelled=lease.cancelled.is_set)
        return self._verify(lease, summary, plan, results, parent, agent, work)

    def _verify(self, lease, summary, plan, results, parent, agent, work):
        mid, profile = lease.mid, lease.brief["profile"]
        report = summary["research"]
        targets = plan["policy"]["methods"]
        contracts = plan["candidates"]
        summary.update(plan=plan, builds={}, next_action="Review previews and freeze a trial protocol")
        for arm, result in results.items():
            files = result.pop("files")
            version = targets[arm]
            summary["builds"][version] = result
            if result["status"] != "ready":
                continue

            def review(candidate, checks, outcomes, observed):
                if profile == "codex":
                    return agent("project_reviewer", {"request": report["briefs"][arm],
                                 "runtime": RUNTIME, "files": candidate, "results": outcomes,
                                 "checks": checks, "browser": observed})
                return {"approved": candidate == source(version),
                        "explanation": "Offline template integrity check against reviewed demo sources."}
            try:
                lease.check()
                archive, evidence = verify_candidate(files, contracts[arm], review, parent=parent,
                                                     screenshot=work.parent / f"{mid}-{version}-failure.png")
                evidence.update(commit=result["commit"], plan_digest=plan["digest"],
                                evidence_digest=report["digest"], source_digest=digest(files))
                self.releases.save(mid, version, (archive, evidence),
                                   revision=lease.revision, lease_token=lease.token)
                result.update(status="verified", digest=evidence["digest"])
            except Exception as exc:
                result.update(status="failed", error=f"{type(exc).__name__}: {str(exc)[:240]}")
        if any(item["status"] != "verified" for item in results.values()):
            summary.update(next_action="Inspect failed tasks and correct the experiment before resuming")
        return summary
