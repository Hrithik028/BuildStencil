"""Bounded, fair dispatch of competing implementations into separate Git trees."""

import copy
import hashlib
import json
import math
from dataclasses import dataclass
from collections import deque
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from time import monotonic
from uuid import uuid4

from buildstencil.agents import call_codex
from buildstencil.worktrees import Conflict, Workspace, WorkspaceError, validate_snapshot


def validate_plans(plans: dict) -> None:
    """A path may have several writers only if dependencies serialize them."""
    if not isinstance(plans, dict) or not plans or len(plans) > 16:
        raise ValueError("Provide 1 to 16 candidate plans")
    for candidate, tasks in plans.items():
        if not isinstance(candidate, str) or not candidate.strip():
            raise ValueError("Missing candidate name")
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 64:
            raise ValueError("Provide 1 to 64 tasks per candidate")
        indexed = {}
        for task in tasks:
            if not isinstance(task, dict):
                raise ValueError("Each task must be an object")
            name = task.get("id")
            if not isinstance(name, str) or not name.strip() or name in indexed:
                raise ValueError("Task IDs must be unique within the candidate")
            if not isinstance(task.get("brief", ""), str):
                raise ValueError("Task brief must be text")
            for key in ("owns", "depends_on"):
                values = task.get(key, [])
                if (not isinstance(values, list) or not all(isinstance(item, str) for item in values)
                        or len(set(values)) != len(values)):
                    raise ValueError(f"Invalid {key}")
            if not task.get("owns"):
                raise ValueError("Each writing task must own at least one file")
            validate_snapshot({path: "#" for path in task["owns"]})
            indexed[name] = task
        ancestors = {}
        while len(ancestors) < len(tasks):
            before = len(ancestors)
            for name, task in indexed.items():
                deps = task.get("depends_on", [])
                if name not in ancestors and all(dep in ancestors for dep in deps):
                    ancestors[name] = set(deps).union(*(ancestors[dep] for dep in deps))
            if len(ancestors) == before:
                raise ValueError("Cyclic, missing or cross-candidate dependency")
        owners = {}
        for name in ancestors:
            for path in indexed[name]["owns"]:
                if path in owners and owners[path] not in ancestors[name]:
                    raise ValueError("Concurrent ownership collision on " + path)
                owners[path] = name


@dataclass(frozen=True)
class Handoff:
    brief: str


def codex_builder(context: dict, *, agent=None, delegate=False) -> dict[str, str] | Handoff:
    """Use a fresh read-only session for each task, without exposing Git."""
    lead = delegate and context["attempt"] == 1 and context["task"] != "repair"
    response = (agent or call_codex)("lead_builder" if lead else "scoped_builder", context)
    files = response["files"]
    if lead and response["specialist"] != "none":
        request = response["specialist"]
        if files != [] or not isinstance(request, str) or not request.strip() or len(request) > 500:
            raise ValueError("Invalid specialist request")
        return Handoff(request)
    if (not isinstance(files, list) or any(not isinstance(f, dict) or set(f) != {"path", "contents"}
                                           for f in files)):
        raise ValueError("Malformed builder output")
    edits = {entry["path"]: entry["contents"] for entry in files}
    if len(edits) != len(files):
        raise ValueError("Duplicate output path")
    return edits


def _invoke(builder, context, queue):
    """Only the coordinator can accept results. A late worker has no write handle."""
    try:
        result = copy.deepcopy(builder(copy.deepcopy(context)))
        error = None
    except Exception as exc:
        result, error = None, str(exc)[:500] or type(exc).__name__
    queue.put((context["lease"], monotonic(), result, error))


def _dispatch(batch, builder, timeout):
    """Allocate slots together so slow Git setup never shortens a peer's lease."""
    queue = Queue()
    threads = []
    expires = monotonic() + timeout
    for _, _, _, context in batch:
        thread = Thread(target=_invoke, args=(builder, context, queue), daemon=True)
        thread.start()
        threads.append(thread)
    responses = {}
    while len(responses) < len(batch):
        try:
            lease, finished, result, error = queue.get(timeout=max(0, expires - monotonic()))
        except Empty:
            break
        if finished <= expires:
            responses[lease] = result, error
    return responses, threads


def run_teams(root: Path, plans: dict, builder=None, *, base_files=None, base_commit=None, parents=None,
              max_workers=2, max_calls=60, timeout=90, max_attempts=1, reserve_calls=0,
              cancelled=None) -> dict[str, dict]:
    """Build an isolated prototype per candidate and retain all committed Git refs.

    Each plan is a list of {id, owns, depends_on, brief}. The builder takes one
    context dictionary and returns {path: contents}. It must be a trusted adapter
    that isolates any untrusted model. With builder=None we use scoped Codex.
    Only validated results from live leases can change coordinator-owned trees.
    A 'ready' result still needs independent product verification before release.
    """
    plans = copy.deepcopy(plans)
    validate_plans(plans)
    if (any(type(v) is not int or v < 1 for v in (max_workers, max_calls, max_attempts))
            or max_workers > 64 or type(timeout) not in (int, float)
            or not math.isfinite(timeout) or not 0 < timeout <= 3600
            or type(reserve_calls) is not int or reserve_calls < 0):
        raise ValueError("Invalid dispatch limits")
    available = max_calls - reserve_calls
    pending = sum(map(len, plans.values()))
    if available < pending:
        raise ValueError("Insufficient call budget for each planned task and the review reserve")

    workspace = Workspace(root, base_files, base_commit)
    parents = parents or {}
    if set(parents) - set(plans) or (parents and (base_files is not None or base_commit is not None)):
        raise ValueError("Specify one shared base or individual candidate parents")
    builder = codex_builder if builder is None else builder
    results = {name: dict(status="building", files={}, commit=None, base_commit=workspace.base,
                          history=[], error=None, quarantined=[]) for name in plans}
    trees, done, retries = {}, {name: set() for name in plans}, {}
    order = deque(plans)
    numbers = {name: i for i, name in enumerate(plans)}
    running = []

    def cleanup(name, tree):
        if not workspace.cleanup(tree):
            results[name]["quarantined"].append(tree.path.name)

    def fail(name, reason):
        results[name].update(status="failed", error=reason)

    def stopped():
        return cancelled is not None and cancelled()

    try:
        for name in plans:
            base = workspace.base
            if name in parents:
                # Verify ancestry and the entire Git snapshot against the saved ZIP.
                commit, files = parents[name]
                base = Workspace(root, base_files=files, base_commit=commit).base
            tree = workspace.checkout(f"c{numbers[name]}-integration", base)
            trees[name] = tree
            results[name].update(branch=tree.branch, commit=tree.commit, base_commit=base)

        while order:
            running = [t for t in running if t.is_alive()]
            capacity = max_workers - len(running)
            if stopped() or not capacity:
                for name in order:
                    fail(name, "Cancelled" if capacity else "Worker slots occupied by expired attempts")
                break

            # The single coordinator owns both reservations. First attempts for
            # remaining tasks cannot be exhausted by another candidate's repair.
            batch = []
            chosen = set()
            idle = 0
            while len(batch) < capacity and idle < len(order):
                name = order[0]
                order.rotate(-1)
                ready = next((t for t in plans[name]
                              if t["id"] not in done[name] and (name, t["id"]) not in chosen
                              and set(t.get("depends_on", [])) <= done[name]), None)
                if ready is None:
                    idle += 1
                    continue
                idle = 0
                key = (name, ready["id"])
                chosen.add(key)
                attempt, feedback = retries.get(key, (0, None))
                if attempt and available <= pending:
                    fail(name, "Repair budget exhausted")
                    order.remove(name)
                    continue
                if not attempt:
                    pending -= 1
                available -= 1
                index = len(results[name]["history"])
                branch = f"c{numbers[name]}-task-{index}"
                tree = workspace.checkout(branch, trees[name].commit)
                context = {
                    "candidate": name, "task": ready["id"], "brief": ready.get("brief", ""),
                    "owns": ready["owns"], "depends_on": ready.get("depends_on", []),
                    "files": tree.files.copy(), "base_commit": tree.commit, "attempt": attempt + 1,
                    "lease": uuid4().hex, "feedback": feedback, "timeout": timeout,
                }
                entry = {k: v for k, v in context.items() if k not in ("files", "brief")}
                entry.update(branch=branch, status="running")
                results[name]["history"].append(entry)
                batch.append((name, tree, entry, context))

            if not batch:
                continue
            responses, workers = _dispatch(batch, builder, timeout)
            running.extend(workers)
            # Apply in deterministic queue order, never completion order.
            for name, tree, entry, context in batch:
                key = (name, context["task"])
                edits, error = responses.get(context["lease"], (None, "Worker lease expired"))
                try:
                    if stopped() or name not in order:
                        raise WorkspaceError("Revoked task lease")
                    if error:
                        raise WorkspaceError(error)
                    if isinstance(edits, Handoff):
                        if entry["attempt"] != 1 or max_attempts < 2 or available <= pending:
                            raise WorkspaceError("No specialist allowance remaining")
                        feedback = "You are the requested specialist. Keep the original scope. " + edits.brief
                        retries[key] = 1, feedback
                        entry.update(status="delegated", specialist=edits.brief)
                        continue
                    entry["commit"] = workspace.commit(tree, edits, context["owns"])
                    if stopped():
                        raise WorkspaceError("Revoked task lease")
                    sha = workspace.integrate(trees[name], tree, context["files"], edits)
                    results[name]["commit"] = sha
                    entry.update(status="integrated", integrated_commit=sha)
                    done[name].add(key[1])
                except (WorkspaceError, ValueError, OSError) as exc:
                    entry.update(status="failed", error=str(exc))
                    if isinstance(exc, Conflict):
                        entry["reconcile"] = True
                    if entry["attempt"] < max_attempts and not stopped() and name in order:
                        retries[key] = entry["attempt"], str(exc)
                    elif name in order:
                        fail(name, str(exc))
                        order.remove(name)
                finally:
                    cleanup(name, tree)

            for name in list(order):
                if len(done[name]) == len(plans[name]):
                    order.remove(name)
                    try:
                        files = validate_snapshot(trees[name].files, complete=True)
                        digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
                        results[name].update(status="ready", files=files.copy(), source_digest=digest)
                    except ValueError as exc:
                        fail(name, str(exc))
    finally:
        for name, tree in trees.items():
            cleanup(name, tree)
        for tree in list(workspace.active.values()):
            if not any(tree.path.name in info["quarantined"] for info in results.values()):
                workspace.cleanup(tree)
    return results
