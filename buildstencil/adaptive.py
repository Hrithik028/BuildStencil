"""Evidence-driven missions with a common test contract and immutable product lineage."""
import hashlib
import json
from contextlib import closing

from buildstencil.containers import ensure_runtime
from buildstencil import studio
from buildstencil.experiments import experiment_context, shared_contract, technical_decision
from buildstencil.planning import builder_input, freeze_plan
from buildstencil.projects import load_project
from buildstencil.releases import verify_candidate
from buildstencil.research import digest, investigate
from buildstencil.runtimes import detect_runtime, runtime_prompt
from buildstencil.strategy import select_strategy, process_deliverable, specialist_tasks
from buildstencil.tasks import codex_builder, run_teams
from buildstencil.worktrees import Workspace, _git


def _resume(owner, lease, work, agent, summary, plan, prior, versions):
    """Resume interrupted agent work only from an explicit resume with the same evidence."""
    if not prior.get("builds") or prior.get("plan", {}).get("digest") != plan["digest"]:
        return None
    if lease.brief.get("repair_limit") == 0:
        return None
    runtime = plan["policy"]["runtime"]
    results, pending, bases = {}, {}, {}
    for arm in plan["candidates"]:
        public = builder_input(plan, arm)
        version = plan["policy"]["methods"][arm]
        saved = prior["builds"].get(version, {})
        rejection = saved.get("error") == "ReplayError: Independent review rejected candidate"
        interrupted = any(s in (saved.get("error") or "") for s in ("agent did not complete", "agent timed out"))
        stalled_repair = (saved.get("previous_attempt",{}).get("commit")==saved.get("commit")
                          and (interrupted or (saved.get("error") or "").startswith("[WinError 32]"))
                          and any(h["task"]=="repair" and h["status"]=="failed" for h in saved["history"]))
        if (version in versions or not saved.get("commit") or saved.get("quarantined")
                or not (interrupted or stalled_repair or (rejection and not saved.get("previous_attempt")))):
            continue
        repo = Workspace(work,base_commit=saved["commit"])
        tree = repo.checkout("resume",saved["commit"])
        try:
            files = tree.files.copy()
        finally:
            repo.cleanup(tree)
        done = {h["task"] for h in saved["history"] if h["status"]=="integrated"}
        tasks = public.pop("tasks")
        todo = [dict(t, depends_on=[dep for dep in t["depends_on"] if dep not in done],
                     brief=t["brief"]+" "+json.dumps(public)+" "+runtime_prompt(runtime))
                for t in tasks if t["id"] not in done]
        if rejection or stalled_repair:
            pending[arm] = [{"id":"repair","owns":sorted(files),"depends_on":[],
                "brief":json.dumps(public)+" "+runtime_prompt(runtime)+
                " Independent review rejected the draft. Recheck every requirement and edge case, "
                "correct implementation and input validation, bound request sizes, and ensure the UI "
                "fully implements the proposed intervention. Return only files you improve."}]
            bases[arm] = (saved["commit"], files)
        elif saved.get("source_digest"):
            if hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest() != saved["source_digest"]:
                raise ValueError("Recovered files differ from the saved source digest")
            results[arm] = dict(saved,files=files,status="ready",error=None)
        elif todo:
            pending[arm] = todo
            bases[arm] = (saved["commit"],files)
    if not (pending or results):
        return None
    ensure_runtime(runtime)
    if pending:
        lease.reserve(0,disk_bytes=2_000_000*len(pending))
        results.update(run_teams(work,pending,lambda c:codex_builder(c,agent=agent),parents=bases,
            max_workers=min(8,lease.brief["limits"]["max_parallel_agents"]),
            max_calls=lease.scheduler.status(lease.mid)["remaining_calls"],
            reserve_calls=len(pending)+len(results),timeout=185,cancelled=lease.cancelled.is_set))
        for arm in pending:
            version = plan["policy"]["methods"][arm]
            original = prior["builds"][version]
            if pending[arm][0]["id"]=="repair":
                results[arm]["previous_attempt"] = original
                if results[arm]["status"]=="ready" and results[arm]["files"]==bases[arm][1]:
                    results[arm].update(status="failed",error="Repair left a rejected snapshot unchanged")
            else:
                results[arm]["history"] = original["history"]+results[arm]["history"]
    parents = {arm:owner.releases.get(lease.mid,version)
               for arm,version in plan["policy"].get("parents",{}).items()}
    _verify(owner,lease,agent,work,plan,results,parents,runtime,owner.store.get(lease.mid)["iterations"]+1)
    builds = dict(prior["builds"])
    builds.update({plan["policy"]["methods"][arm]:v for arm,v in results.items()})
    decision = technical_decision(builds,next(iter(plan["candidates"].values())))
    return dict(summary,plan=plan,builds=builds,evaluation=decision,resumed=True,waiting=True,
                progress=bool(decision["verified"]),next_action="Inspect failed gates" if decision["failed"]
                else "Compare verified alternatives with the current workflow using approved observations")


def recover_commit(owner, lease, arm, commit, agent):
    """Verify an explicitly selected repair committed just before a checkpoint failure."""
    mid = lease.mid
    with closing(owner.store.connect()) as db:
        for row in db.execute("SELECT operation,response FROM mission_events WHERE mission_id=? ORDER BY revision DESC",(mid,)):
            if row["operation"] == "action":
                continue
            if row["operation"] != "checkpoint":
                raise ValueError("New evidence requires another investigation")
            prior = json.loads(row["response"]).get("details",{})
            if prior.get("plan"):
                break
        else:
            raise ValueError("Missing frozen comparison")
    plan = prior["plan"]
    builder_input(plan,arm)
    version = plan["policy"]["methods"][arm]
    old = prior["builds"][version]
    if old["status"]!="failed" or lease.brief["profile"]!="adaptive":
        raise ValueError("Only a failed adaptive build can be recovered")
    work = owner.store.path.parent/"products"/mid
    repo = Workspace(work,base_commit=commit)
    if _git(repo.repo,"show","-s","--format=%P",commit)!=old["commit"]:
        raise ValueError("Repair must be a direct successor of this draft")
    tree = repo.checkout("recover",commit)
    try:
        files=tree.files.copy()
    finally:
        repo.cleanup(tree)
    if _git(repo.repo,"rev-parse",commit+"^{tree}")==_git(repo.repo,"rev-parse",old["commit"]+"^{tree}"):
        raise ValueError("No change to the rejected draft")
    item=dict(files=files,commit=commit,base_commit=old["commit"],status="ready",previous_attempt=old,
              history=[{"task":"recovered-repair","status":"integrated","integrated_commit":commit}],
              source_digest=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest())
    parents={k:owner.releases.get(mid,v) for k,v in plan["policy"].get("parents",{}).items()}
    _verify(owner,lease,agent,work,plan,{arm:item},parents,plan["policy"]["runtime"],
            owner.store.get(mid)["iterations"]+1)
    builds=prior["builds"]|{version:item}
    evaluation=technical_decision(builds,plan["candidates"][arm])
    return dict(prior,builds=builds,evaluation=evaluation,waiting=True,progress=item["status"]=="verified",
                next_action="Inspect unresolved failures" if evaluation["failed"] else "Review verified previews")


def _sources(brief, sources, outcome):
    evidence = [{"id":f"supplied-{n}", "kind":"provided", "text":text}
                for n,text in enumerate(brief["evidence"])]
    if outcome:
        evidence.append({"id":"field-summary", "kind":"observed_aggregate",
                         "text":json.dumps(outcome,sort_keys=True)})
    if not evidence and not sources and (brief["profile"] == "studio" or select_strategy(brief)["route"]=="web"):
        evidence.append({"id":"requirements", "kind":"requirement", "text":brief["objective"]})
    if len(sources)+len(evidence)>64:
        raise ValueError("Review and consolidate the evidence before continuing")
    return evidence+sources


def _parent(owner, mid, versions, notes, runtime, arm):
    if not versions:
        return None, None
    explicit = notes[-1].get("candidate") if notes else None
    incumbent = owner.store.get(mid)["recommendation"]
    ancestors = [v for v in versions if v.startswith(arm+"-") and v[2:].isdigit()]
    chosen = explicit or incumbent or max(ancestors,key=lambda v:int(v[2:]),default=None)
    if chosen is None:
        return None,None
    if chosen not in versions:
        raise ValueError("The selected parent is not a verified release")
    package = owner.releases.get(mid, chosen)
    if detect_runtime(load_project(package[0])[0]) != runtime:
        raise ValueError("Parent runtime differs from requested runtime")
    return chosen,package


def _verify(owner, lease, agent, work, plan, results, parents, runtime, generation):
    for arm, item in results.items():
        files = item.pop("files")
        if item["status"]!="ready":
            continue
        version = plan["policy"]["methods"][arm]
        def review(candidate, checks, outcomes, observed):
            review_result = agent("project_reviewer", {"request":plan["candidates"][arm]["brief"],
                    "interface":plan["candidates"][arm]["interface"],
                    "constraints":plan["constraints"],"runtime":runtime_prompt(runtime),
                    "files":candidate,"results":outcomes,"checks":checks,"browser":observed})
            if not review_result.get("approved"):
                item["review_objection"] = str(review_result.get("explanation",""))[:1000]
            return review_result
        lease.check()
        try:
            if lease.brief.get("kind") in ("cli", "library"):
                if files.get("app.py") != lease.brief["seed"]["app.py"] or "tool.py" not in files:
                    raise ValueError("Tool adapter changed")
            if detect_runtime(files)!=runtime:
                raise ValueError("Runtime did not match the selected stack")
            for retry in range(2):
                try:
                    archive, evidence = verify_candidate(
                        files, plan["candidates"][arm], review, parent=parents.get(arm),
                        challenge=lease.brief.get("challenge"),
                        screenshot=work.parent/f"{lease.mid}-{version}-failure.png")
                    break
                except Exception as error:
                    failure = _diagnosis(error)
                    if (retry or not lease.brief.get("repair_limit")
                            or failure not in ("review_interrupted", "environment")
                            or owner.store.clock() + 160 >= lease.deadline
                            or lease.scheduler.status(lease.mid)["remaining_calls"] < len(results)):
                        raise
                    lease.check()
                    item["verification_retry"] = failure
            evidence.update(commit=item["commit"], plan_digest=plan["digest"], runtime=runtime,
                            generation=generation,evidence_digest=plan["evidence_digest"],
                            source_digest=digest(files))
            owner.releases.save(lease.mid,version,(archive,evidence),revision=lease.revision,
                                lease_token=lease.token)
            item.update(status="verified",digest=evidence["digest"])
        except Exception as exc:
            lease.check()
            item["diagnosis"] = _diagnosis(exc)
            item.update(status="failed",error=f"{type(exc).__name__}: {str(exc)[:240]}")


def _diagnosis(error):
    """Only send fixed categories to repair workers. Raw diagnostics can include hidden answers."""
    from buildstencil.agents import AgentError
    from buildstencil.containers import ContainerError
    from buildstencil.workflow import ReplayError
    if isinstance(error, AgentError) and "project_reviewer agent" in str(error):
        return "review_interrupted"
    if isinstance(error, ContainerError):
        return "browser" if "Browser assertion failed" in str(error) else "environment"
    if isinstance(error, ReplayError):
        if "Independent review rejected" in str(error):
            return "review_rejected"
        if "startup" in str(error):
            return "startup"
        return "contract"
    if type(error).__module__.startswith("playwright."):
        return "browser"
    if isinstance(error, ValueError):
        return "runtime"
    return "unknown"


def _repair(owner, lease, agent, work, plan, results, snapshots, parents, runtime, generation, build):
    hints = {
        "browser": "Inspect UI event handlers, visible feedback, DOM IDs and error recovery.",
        "startup": "Check imports, entry point, server binding and health response.",
        "contract": "Trace each endpoint, valid and invalid inputs, and state transitions.",
        "review_rejected": "Audit edge cases, concurrency and adherence to the original requirements.",
        "runtime": "Check the interpreter, imports and requested runtime.",
    }
    limit = lease.brief.get("repair_limit", 1)
    workers = min(8, lease.brief["limits"]["max_parallel_agents"])
    seen = {arm: {digest(files)} for arm, files in snapshots.items()}
    for attempt in range(limit):
        repairs = {}
        for arm, files in snapshots.items():
            old = results[arm]
            if old["status"] != "failed" or old.get("quarantined"):
                continue
            hint = hints.get(old.get("diagnosis"))
            if not hint and lease.brief["profile"] == "studio":
                continue
            public = builder_input(plan, arm)
            public.pop("tasks")
            instructions = (hint or "Review the application against all requirements.")
            if attempt:
                instructions += " Reconsider the previous approach and change the failing design."
            owned = set(files)
            if lease.brief.get("kind") in ("cli", "library"):
                owned.discard("app.py")
            repairs[arm] = [dict(id="repair", owns=sorted(owned), depends_on=[],
                                 brief=json.dumps(public) + " " + runtime_prompt(runtime) +
                                 " " + instructions + " Return only changed files.")]
        available = lease.scheduler.status(lease.mid)["remaining_calls"]
        if not repairs or available < 2 * len(repairs) + 2 or owner.store.clock() + 200 >= lease.deadline:
            break
        lease.reserve(0, disk_bytes=2_000_000 * len(repairs))
        bases = {arm: (results[arm]["commit"], snapshots[arm]) for arm in repairs}
        fixed = run_teams(work, repairs, build, parents=bases, max_workers=workers,
                          max_calls=2 * len(repairs), reserve_calls=len(repairs), timeout=185,
                          cancelled=lease.cancelled.is_set)
        snapshots = {}
        for arm, item in fixed.items():
            if item["status"] == "ready":
                key = digest(item["files"])
                if key in seen[arm]:
                    item.update(status="failed", error="Repair repeated a rejected snapshot")
                else:
                    seen[arm].add(key)
                    snapshots[arm] = item["files"]
        _verify(owner, lease, agent, work, plan, fixed, parents, runtime, generation)
        for arm, item in fixed.items():
            item.update(previous_attempt=results[arm], repair_round=attempt + 1)
            results[arm] = item


def iterate(owner, lease, work, agent, previous, sources, versions, notes, prior_run):
    mid, brief = lease.mid,lease.brief
    limits = brief["limits"]
    store = owner.store
    previous_plan, outcome = experiment_context(store,mid)
    dynamic = brief["profile"] == "studio"
    frozen = None
    if brief.get("auto_challenge"):
        from buildstencil import challenges
        frozen = challenges.load(store, mid)
        if frozen:
            brief["challenge"] = frozen["checks"]
    selector = studio.strategy_for if dynamic else select_strategy
    strategy = selector(brief)
    available = lease.scheduler.status(mid)["remaining_calls"]
    summary = {"strategy":strategy, "progress":False,"waiting":True}
    if outcome:
        summary["outcome"]=outcome
        if outcome["violations"]:
            return dict(summary,next_action="Resolve the observed guardrail breach before further builds")
        if outcome["slots_missing"]:
            return dict(summary,next_action="Wait for complete observations before revising the product")
    if strategy["route"]=="web" and available < 3:
        return dict(summary,next_action="Insufficient remaining calls for the next complete experiment")
    records = _sources(brief,sources,outcome)
    report = investigate(brief["problem"],records,previous=previous,now=store.clock(),cap=64,
                         retry=brief.get("auto_recover", False) and available >= strategy["calls_required"] + 3,
                         parallel=limits["max_parallel_agents"],
                         agent=agent if strategy["route"]=="web" else None)
    strategy = selector(brief,report)
    summary.update(strategy=strategy,research=report,progress=bool(report["changed"]),
                   waiting=not (brief["public_query"] or brief.get("public_sources")),next_action=strategy["rationale"])
    if strategy["route"]!="web" or report["decision"]!="build":
        if strategy["route"]=="process":
            summary.update(deliverable=process_deliverable(brief,report),progress=True)
        elif strategy["route"]=="unsupported":
            summary.update(waiting=True)
        return summary
    if any(row["status"]=="failed" for row in report["evidence"]):
        return dict(summary,next_action="Restore missing sources before building")
    if previous_plan and not report["changed"]:
        if not brief["public_query"] and not brief.get("public_sources"):
            resumed = _resume(owner,lease,work,agent,summary,previous_plan,prior_run,versions)
            if resumed:
                return resumed
        return dict(summary,next_action="Await changed evidence or a completed observation before rebuilding")

    if available < strategy["calls_required"]:
        return dict(summary,waiting=True,next_action="Insufficient remaining calls for the next complete experiment")

    runtime = strategy["runtime"]
    runtime_text = runtime_prompt(runtime)
    ensure_runtime(runtime)
    if frozen:
        benchmark = frozen["benchmark"]
    elif previous_plan:
        # Reuse the complete independent case bank. No redefinition after seeing results.
        old = next(iter(previous_plan["candidates"]))
        builder_input(previous_plan,old)
        benchmark = {k:previous_plan["candidates"][old][k]
                     for k in ("checks","holdout_ids","interface","journey")}
        if dynamic:
            benchmark["kind"] = "web" if brief["kind"] == "web" else "api"
    elif dynamic:
        benchmark = studio.design(brief, runtime, agent)
        if not benchmark:
            return dict(summary,waiting=True,next_action="The requested capabilities exceed this project runtime.")
    else:
        benchmark = shared_contract(dict(brief,runtime=runtime),agent,runtime_text)
    if brief.get("auto_challenge"):
        frozen = frozen or challenges.prepare(store, lease, benchmark, agent)
        if not frozen:
            return dict(summary, waiting=True, next_action="Resolve independent challenge ambiguity before building")
        brief["challenge"] = frozen["checks"]
        summary["challenge_digest"] = digest(frozen["checks"])
    generation = store.get(mid)["iterations"]+1
    arms = list(report["briefs"])[:strategy["max_candidates"]]
    targets = {arm:f"{arm}-{lease.revision}" for arm in arms}
    lineage = {arm:_parent(owner,mid,versions,notes,runtime,arm) for arm in arms}
    parent_names = {arm:name for arm,(name,_) in lineage.items() if name}
    parents = {arm:package for arm,(_,package) in lineage.items() if package}
    requirements = {"objective":brief["objective"],"audience":brief["audience"],
                    "metric":brief["success_metric"],"constraints":brief["constraints"],
                    "change_requests":[n["text"] for n in notes[-4:]],"field_evaluation":outcome}
    if dynamic and brief.get("learn_from"):
        from buildstencil.operations import experience, repair_lessons
        history = experience(store, brief["learn_from"])
        requirements["prior_runtime_counts"] = strategy["prior_runtime_counts"] = history
        lessons = repair_lessons(store, brief["learn_from"], runtime)
        if lessons:
            requirements["prior_repairs"] = strategy["prior_repairs"] = lessons
    candidates = {}
    if dynamic:
        remaining = lease.scheduler.status(mid)["remaining_calls"]
        slots = (remaining - max(2, len(arms))) // len(arms)
        allowance = min(8, slots - (2 if slots >= 4 else 1))
        if allowance < 1:
            return dict(summary,waiting=True,next_action="Not enough budget for a team and independent review.")
        strategy["max_tasks_per_arm"] = allowance
    for arm in arms:
        spec = json.dumps({"requirements":requirements,"runtime":runtime_text,
                           "hypothesis":report["briefs"][arm],"contract":benchmark["interface"]})
        if dynamic:
            files = load_project(parents[arm][0])[0] if arm in parents else brief["seed"]
            tasks = studio.organize(brief, runtime, spec, allowance, agent, files, replan=slots >= 4)
            strategy["specialists"].extend(t["role"] for t in tasks)
        else:
            tasks = specialist_tasks(strategy,spec,arm=arm)
        candidates[arm] = dict(benchmark,tasks=tasks)
    plan = freeze_plan(report,{"control":"manual","methods":{"manual":"current-workflow",**targets},
                              "problem":brief["problem"],"evaluation":"shared technical benchmark",
                              "runtime":runtime,"parents":parent_names,"metric":brief["success_metric"]},
                       candidates,budget=available,constraints=brief["constraints"])
    plans = {}
    for arm in arms:
        public = builder_input(plan,arm)
        tasks = public.pop("tasks")
        plans[arm] = [dict(t,brief=t.get("brief","")+" "+json.dumps(public)+" "+runtime_text) for t in tasks]
    remaining = lease.scheduler.status(mid)["remaining_calls"]
    needed = sum(map(len,plans.values()))
    if remaining < needed+len(arms):
        return dict(summary,waiting=True,next_action="Review the budget for all builders and reviewers")
    bases = {arm:(p[1]["commit"],load_project(p[0])[0]) for arm,p in parents.items()}
    lease.reserve(0,disk_bytes=2_000_000*len(arms))
    def build(context):
        lease.check()
        return codex_builder(context, agent=agent, delegate=brief.get("delegate", False))
    results = run_teams(work,plans,build,parents=bases,base_files=None if bases else brief.get("seed"),
                        max_workers=min(8,limits["max_parallel_agents"]),
                        max_calls=remaining,reserve_calls=max(2,len(arms)) if dynamic else len(arms),
                        max_attempts=2 if dynamic and brief["repair_limit"] else 1,timeout=100,
                        cancelled=lease.cancelled.is_set)
    snapshots = {arm:item["files"] for arm,item in results.items() if item["status"]=="ready"}
    _verify(owner,lease,agent,work,plan,results,parents,runtime,generation)
    _repair(owner, lease, agent, work, plan, results, snapshots, parents, runtime, generation, build)
    builds = {targets[arm]:item for arm,item in results.items()}
    decision = technical_decision(builds,benchmark)
    action = ("Inspect failed gates and add new evidence before repair" if decision["failed"]
              else "Compare the verified alternatives with the current workflow using approved observations")
    return dict(summary,plan=plan,builds=builds,evaluation=decision,parents=parent_names,
                next_action=action,progress=bool(decision["verified"] or report["changed"]))

