"""Restart fencing and reconciliation for managed product directories."""
from contextlib import closing, contextmanager
import json
import re
import sqlite3

from buildstencil.worktrees import Tree, Workspace, WorkspaceError, _git, _read, _regular


@contextmanager
def exclusive(store, mid):
    """A kernel-held SQLite write lock disappears on process exit, even after a crash."""
    if not re.fullmatch("[0-9a-f]{32}", mid):
        raise ValueError("Invalid mission ID")
    lock = store.path.with_name(f"{store.path.name}.{mid}.lock")
    with closing(sqlite3.connect(lock, timeout=0)) as db:
        db.execute("BEGIN IMMEDIATE")
        yield


def idle(store, mid):
    try:
        with exclusive(store, mid):
            return True
    except sqlite3.Error:
        return False


def reconcile(root, check):
    """Retain dirty trees on their original branches. Never merge orphan edits."""
    ws = Workspace(root)
    records = list(ws.records.iterdir())
    if len(records) > 64 or any(not re.fullmatch(r"[0-9a-f]{12}\.json", p.name) for p in records):
        raise WorkspaceError("Unexpected registry")
    names = {p.stem for p in records}
    if {p.name for p in ws.trees.iterdir()} != names:
        raise WorkspaceError("Unmatched worktree")
    result = dict(cleaned=[], preserved=[])
    for record in records:
        check()
        _regular(record)
        path = ws.trees / record.stem
        _regular(path, directory=True)
        _regular(path / ".git")
        info = json.loads(record.read_text(encoding="utf8"))
        branch = info["branch"]
        marker = (path / ".git").read_bytes()
        admin = ws.repo / ".git" / "worktrees" / path.name
        _regular(admin.parent, directory=True)
        _regular(admin, directory=True)
        _regular(admin / "gitdir")
        if (info["path"] != str(path) or path.resolve() != path
                or not re.fullmatch(r"codex/[a-f0-9]{16}/[a-z0-9-]{1,40}", branch)
                or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", info["base"])
                or marker.decode().strip() != "gitdir: " + admin.as_posix()
                or (admin / "gitdir").read_text(encoding="utf8").strip() != (path / ".git").as_posix()
                or _git(path, "symbolic-ref", "--short", "HEAD") != branch):
            raise WorkspaceError("Inconsistent worktree identity")
        head = _git(path, "rev-parse", "HEAD")
        _git(ws.repo, "merge-base", "--is-ancestor", ws.base, info["base"])
        _git(ws.repo, "merge-base", "--is-ancestor", info["base"], head)
        try:
            files = _read(path)
            # Check ignored files and assume-unchanged entries independently of status.
            tracked = set(_git(path, "ls-tree", "-r", "--name-only", "-z", head).split("\0")) - {""}
            if tracked != files.keys() or any(
                    _git(path, "hash-object", "--no-filters", "--", name) !=
                    _git(path, "rev-parse", head + ":" + name) for name in files):
                raise WorkspaceError("Local edits")
            tree = Tree(path, branch, head, marker, files)
            ws.active[path] = tree
            check()
            if ws.cleanup(tree):
                result["cleaned"].append(path.name)
                continue
        except (ValueError, WorkspaceError, OSError):
            pass
        result["preserved"].append(path.name)
    return result
