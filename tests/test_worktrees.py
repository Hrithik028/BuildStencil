"""M3 exercises real Git checkouts inside disposable product repositories."""
import subprocess
from threading import Barrier, Event
from unittest.mock import patch

import pytest

from buildstencil.tasks import codex_builder, run_teams, validate_plans
from buildstencil.worktrees import Conflict, Workspace, WorkspaceError


def task(name, path="app.py", depends=()):
    return {"id": name, "owns": [path], "depends_on": list(depends), "brief": "example"}


@pytest.mark.parametrize("tasks", [
    [task("same"), task("same")],
    [task("a"), task("b")],
    [task("a", depends=["b"]), task("b", depends=["a"])],
    [task("a", depends=["other"])],
    [task("a", path="../app.py")],
    [task("a", path=".git/config")],
    [task("a", path="aux.py")],
])
def test_reject_invalid_graph_before_checkout(tmp_path, tasks):
    with pytest.raises(ValueError):
        run_teams(tmp_path, {"A": tasks, "B": [task("other")]})
    assert not list(tmp_path.iterdir())


def test_serialized_ownership_and_scoped_codex():
    validate_plans({"A": [task("third", depends=["second"]),
                          task("second", "f.py", ["first"]), task("first")]})
    with patch("buildstencil.tasks.call_codex", return_value={
        "files": [{"path": "f.py", "contents": "content"}],
    }) as codex:
        assert codex_builder({"owns": ["f.py"]}) == {"f.py": "content"}
        codex.assert_called_once_with("scoped_builder", {"owns": ["f.py"]})


def test_candidate_overlap_late_dependencies_and_followup(tmp_path):
    barrier = Barrier(2, timeout=5)
    started = []
    plan = [task("logic", "logic.py"), task("page", "index.html"),
            task("server", depends=["logic", "page"])]

    def build(c):
        name = c["candidate"]
        started.append((name, c["task"]))
        if c["task"] == "logic":
            barrier.wait()
        if c["task"] == "server":
            assert c["files"] == {"logic.py": name, "index.html": name}
            assert "root" not in c and "path" not in c
        c["files"].clear()  # Mutation must not affect the coordinator's snapshot.
        return {c["owns"][0]: name}

    result = run_teams(tmp_path, {"A": plan, "B": plan}, build, max_workers=2)
    a, b = result["A"], result["B"]
    assert a["status"] == b["status"] == "ready"
    assert a["base_commit"] == b["base_commit"]
    assert a["commit"] != b["commit"] and a["source_digest"] != b["source_digest"]
    assert set(started[:2]) == {("A", "logic"), ("B", "logic")}
    assert len({entry["lease"] for result in (a, b) for entry in result["history"]}) == 6
    assert not list((tmp_path / "trees").iterdir())
    assert not list((tmp_path / "registry").iterdir())

    next_version = run_teams(tmp_path, {"V2": [task("revise")]},
                             lambda c: {"app.py": "better"}, base_commit=a["commit"])["V2"]
    assert next_version["files"] == {"app.py": "better", "logic.py": "A", "index.html": "A"}
    for candidate, saved in result.items():
        old = subprocess.check_output(["git", "show", saved["commit"] + ":app.py"],
                                      cwd=tmp_path / "product")
        assert old.decode() == candidate


def test_sibling_failure_and_unowned_edits_are_isolated(tmp_path):
    def build(context):
        if context["candidate"] == "A":
            return {"app.py": "should not appear", "../outside.txt": "no"}
        return {"app.py": "ok"}

    plans = {"A": [task("change")], "B": [task("change")]}
    result = run_teams(tmp_path, plans, build)
    assert result["A"]["status"] == "failed"
    assert result["A"]["commit"] == result["A"]["base_commit"]
    assert result["B"]["status"] == "ready" and result["B"]["files"] == {"app.py": "ok"}
    assert not (tmp_path / "outside.txt").exists()
    solo = run_teams(tmp_path, {"B": plans["B"]}, build)
    assert solo["B"]["source_digest"] == result["B"]["source_digest"]


def test_dirty_and_escaped_worktrees_are_never_removed(tmp_path):
    owner = tmp_path / "owner"
    owner.mkdir()
    (owner / "draft").write_text("untouched")
    with pytest.raises(WorkspaceError):
        Workspace(owner)
    workspace = Workspace(tmp_path / "private")
    tree = workspace.checkout("c0-integration", workspace.base)
    registered = tree.path
    tree.path = owner
    assert not workspace.cleanup(tree)
    assert (owner / "draft").read_text() == "untouched"
    tree.path = registered
    (tree.path / "test.txt").write_text("unexpected")
    with pytest.raises(WorkspaceError, match="Unexpected"):
        workspace.commit(tree, {"app.py": "x"}, ["app.py"])
    assert not workspace.cleanup(tree)
    assert (tree.path / "test.txt").read_text() == "unexpected"
    assert list(workspace.records.iterdir())


def test_conflict_preserves_prior_candidate_and_retry_uses_new_base(tmp_path):
    workspace = Workspace(tmp_path)
    target = workspace.checkout("c0-integration", workspace.base)
    original = workspace.checkout("c0-task-0", workspace.base)
    competing = workspace.checkout("c0-task-1", workspace.base)
    for branch, text in [(original, "first"), (competing, "second")]:
        workspace.commit(branch, {"app.py": text}, ["app.py"])
    prior = workspace.integrate(target, original, {}, {"app.py": "first"})
    with pytest.raises(Conflict):
        workspace.integrate(target, competing, {}, {"app.py": "second"})
    assert target.commit == prior and target.files == {"app.py": "first"}
    fix = workspace.checkout("c0-task-2", prior)
    assert fix.files == {"app.py": "first"}
    workspace.commit(fix, {"app.py": "reconciled"}, ["app.py"])
    workspace.integrate(target, fix, {"app.py": "first"}, {"app.py": "reconciled"})
    assert target.files["app.py"] == "reconciled"
    sibling = workspace.checkout("c1-integration", workspace.base)
    with pytest.raises(WorkspaceError, match="another candidate"):
        workspace.integrate(sibling, fix, {"app.py": "first"}, {"app.py": "reconciled"})
    assert sibling.commit == workspace.base
    for tree in (original, competing, fix, target, sibling):
        assert workspace.cleanup(tree)


def test_linked_file_stays_quarantined(tmp_path):
    workspace = Workspace(tmp_path)
    tree = workspace.checkout("c0-task-1", workspace.base)
    foreign = tmp_path / "local.txt"
    foreign.write_text("unrelated")
    try:
        (tree.path / "app.py").hardlink_to(foreign)
    except PermissionError:
        pytest.skip("This filesystem sandbox does not allow hard links")
    assert not workspace.cleanup(tree)
    assert foreign.read_text() == "unrelated"


def test_detached_worktree_stays_quarantined(tmp_path):
    workspace = Workspace(tmp_path)
    other = workspace.checkout("c1-task-1", workspace.base)
    subprocess.run(["git", "switch", "--detach", "-q"], cwd=other.path, check=True)
    assert not workspace.cleanup(other)


def test_cancelled_builder_cannot_commit(tmp_path):
    cancelled = Event()

    def builder(context):
        cancelled.set()
        return {"app.py": "must not appear"}

    result = run_teams(tmp_path, {"A": [task("server")]}, builder, cancelled=cancelled.is_set)["A"]
    assert result["status"] == "failed" and result["commit"] == result["base_commit"]
    assert not list((tmp_path / "trees").iterdir())


def test_inflight_can_expire_without_late_write(tmp_path):
    release, finished = Event(), Event()

    def stuck(context):
        release.wait(10)
        finished.set()
        return {"app.py": "late"}

    try:
        result = run_teams(tmp_path, {"A": [task("slow")]}, stuck, timeout=0.05)["A"]
        assert result["status"] == "failed" and "expired" in result["error"]
    finally:
        release.set()
    assert finished.wait(1)
    assert result["commit"] == result["base_commit"]
    assert not list((tmp_path / "trees").iterdir())


def test_retry_respects_reserved_calls(tmp_path):
    plans = {"a": [task("server")]}
    attempts = []

    def flaky(context):
        attempts.append(context)
        if context["attempt"] == 1:
            raise ValueError("repair")
        assert context["feedback"] == "repair"
        return {"app.py": "valid"}

    with pytest.raises(ValueError, match="budget"):
        run_teams(tmp_path, plans, flaky, reserve_calls=1, max_calls=1)
    result = run_teams(tmp_path, plans, flaky, max_attempts=3, reserve_calls=1, max_calls=2)
    assert len(attempts) == 1 and result["a"]["status"] == "failed"
    result = run_teams(tmp_path, plans, flaky, max_attempts=3, reserve_calls=1, max_calls=3)
    assert len(attempts) == 3 and result["a"]["status"] == "ready"
    assert len({attempt["lease"] for attempt in attempts}) == 3
