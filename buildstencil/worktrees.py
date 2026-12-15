"""Coordinator-owned Git operations for disposable product workspaces.

Workers receive strings only, never a Git handle or an execution directory.
Do not point this at the service checkout. Each product owns a dedicated root.
"""

import json
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from buildstencil.agents import AgentError
from buildstencil.projects import validate_files


class WorkspaceError(RuntimeError):
    pass


class Conflict(WorkspaceError):
    """The assigned file changed after dispatch. Replan from the new head."""


def validate_snapshot(files: dict[str, str], *, complete=False) -> dict[str, str]:
    """Use the same file constraints for generated and packaged sources."""
    if not isinstance(files, dict):
        raise ValueError("Expected a mapping of file paths to contents")
    entries = [{"path": key, "contents": text} for key, text in files.items()]
    if not complete and "app.py" not in files and "app.js" not in files:
        entries.append({"path": "app.py", "contents": "# pending"})
    try:
        validate_files(entries)
    except AgentError as error:
        raise ValueError(str(error)) from error
    return files


def _regular(path: Path, *, directory=False):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or stat.S_ISLNK(info.st_mode)
            or (directory and not stat.S_ISDIR(info.st_mode))
            or (not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))):
        raise WorkspaceError(f"Unsafe workspace entry: {path.name}")


def _git(cwd: Path, *args: str) -> str:
    # Unset inherited index, worktree, arbitrary config and credential overrides.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "BUILDSTENCIL_"))}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    command = [
        "git", "-c", "user.name=BuildStencil", "-c", "user.email=builder@stencil.invalid",
        "-c", "core.autocrlf=false", "-c", "core.longpaths=true", "-c", "core.hooksPath=" + os.devnull,
        *args,
    ]
    try:
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                                timeout=30, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as error:
        raise WorkspaceError("Could not execute local Git") from error
    if result.returncode:
        raise WorkspaceError(f"Git {args[0]} failed: {result.stderr.strip()[:512]}")
    return result.stdout.rstrip("\r\n")


def _read(path: Path) -> dict[str, str]:
    """Inspect the complete working tree, including ignored files."""
    files = {}
    for item in path.rglob("*"):
        rel = item.relative_to(path).as_posix()
        if rel == ".git":
            continue
        if item.is_dir():
            _regular(item, directory=True)
            if not any(item.iterdir()):
                raise WorkspaceError("Unexpected empty directory in worktree")
            continue
        _regular(item)
        if item.stat().st_size > 32768 or len(files) >= 16:
            raise WorkspaceError("Workspace exceeds project file limits")
        files[rel] = item.read_bytes().decode("utf-8")
    return validate_snapshot(files)


def _write(root: Path, files: dict[str, str]):
    for name, contents in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.resolve().is_relative_to(root):
            raise WorkspaceError("Output escapes worktree")
        if target.exists():
            _regular(target)
        target.write_bytes(contents.encode("utf-8"))


@dataclass
class Tree:
    path: Path
    branch: str
    commit: str
    marker: bytes
    files: dict[str, str]


class Workspace:
    def __init__(self, root: Path, base_files=None, base_commit=None):
        self.root = Path(root).absolute()
        if self.root.resolve() != self.root:
            raise WorkspaceError("Use a canonical product directory without links")
        self.root.mkdir(parents=True, exist_ok=True)
        self.repo = self.root / "product"
        self.trees = self.root / "trees"
        self.records = self.root / "registry"
        self.run_id = uuid4().hex[:16]
        self.active: dict[Path, Tree] = {}
        marker = self.root / "stencil.json"
        if base_commit is not None and not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", base_commit):
            raise ValueError("Use an immutable product commit ID")
        if not marker.exists():
            if any(self.root.iterdir()) or base_commit:
                raise WorkspaceError("Provide an empty or registered BuildStencil product root")
            files = validate_snapshot({} if base_files is None else base_files)
            self.repo.mkdir()
            self.trees.mkdir()
            self.records.mkdir()
            _git(self.repo, "init", "--quiet", "--initial-branch=seed", "--template=")
            _write(self.repo, files)
            _git(self.repo, "add", "--all")
            _git(self.repo, "commit", "--allow-empty", "-qm", "Seed managed product")
            marker.write_text(json.dumps({"seed": _git(self.repo, "rev-parse", "HEAD")}), encoding="utf-8")
        _regular(marker)
        for folder in (self.repo, self.repo / ".git", self.trees, self.records):
            _regular(folder, directory=True)
        seed = json.loads(marker.read_text(encoding="utf-8"))["seed"]
        if _git(self.repo, "rev-parse", "refs/heads/seed") != seed:
            raise WorkspaceError("Product seed changed")
        self.base = base_commit or seed
        if base_commit:
            _git(self.repo, "merge-base", "--is-ancestor", seed, base_commit)
        if base_files is not None:
            # Refuse to restart with a different seed or a mismatched verified parent.
            tree = self.checkout("base", self.base)
            try:
                if tree.files != base_files:
                    raise WorkspaceError("Input files differ from the selected product commit")
            finally:
                self.cleanup(tree)

    def checkout(self, purpose: str, commit: str) -> Tree:
        if not re.fullmatch("[a-z0-9-]{1,40}", purpose) or not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", commit):
            raise WorkspaceError("Invalid internal worktree identifier")
        _regular(self.trees, directory=True)
        branch = f"codex/{self.run_id}/{purpose}"
        name = uuid4().hex[:12]
        path = self.trees / name
        record = self.records / (name + ".json")
        record.write_text(json.dumps({"path": str(path), "branch": branch, "base": commit}), encoding="utf-8")
        _git(self.repo, "worktree", "add", "-q", "-b", branch, str(path), commit)
        _regular(path, directory=True)
        _regular(path / ".git")
        tree = Tree(path, branch, commit, (path / ".git").read_bytes(), _read(path))
        self.active[path] = tree
        return tree

    def _check(self, tree: Tree):
        path = tree.path
        if (self.active.get(path) is not tree or path.parent != self.trees
                or path.resolve() != path or not path.is_relative_to(self.root)):
            raise WorkspaceError("Unregistered worktree")
        _regular(path, directory=True)
        _regular(path / ".git")
        if (path / ".git").read_bytes() != tree.marker:
            raise WorkspaceError("Worktree metadata changed")
        if (_read(path) != tree.files or _git(path, "status", "--porcelain", "--untracked-files=all")
                or _git(path, "rev-parse", "HEAD") != tree.commit
                or _git(path, "symbolic-ref", "--short", "HEAD") != tree.branch):
            raise WorkspaceError("Unexpected worktree changes. Preserving the tree for review")

    def commit(self, tree: Tree, edits: dict[str, str], owns: list[str]) -> str:
        self._check(tree)
        if not isinstance(edits, dict) or not edits or edits.keys() - set(owns):
            raise WorkspaceError("Worker output exceeds declared file ownership or is empty")
        expected = validate_snapshot(tree.files | edits)
        _write(tree.path, edits)
        if _read(tree.path) != expected:
            raise WorkspaceError("Unexpected workspace contents after edit")
        _git(tree.path, "add", "--", *edits)
        changed = set(_git(tree.path, "diff", "--cached", "--name-only", "-z").split("\0")) - {""}
        if changed != {name for name, text in edits.items() if tree.files.get(name) != text}:
            raise WorkspaceError("Staged diff differs from approved edits")
        _git(tree.path, "commit", "--allow-empty", "-qm", "Complete " + tree.branch)
        tree.files = expected
        tree.commit = _git(tree.path, "rev-parse", "HEAD")
        return tree.commit

    def integrate(self, target: Tree, task: Tree, base: dict, edits: dict) -> str:
        owner = target.branch.removesuffix("-integration")
        if target.branch == owner or not task.branch.startswith(owner + "-task-"):
            raise WorkspaceError("Cannot integrate another candidate's task")
        self._check(target)
        self._check(task)
        if any(target.files.get(name) != base.get(name) for name in edits):
            raise Conflict("An owned path changed. Reconcile from the new integration commit")
        expected = validate_snapshot(target.files | edits)
        try:
            _git(target.path, "cherry-pick", "--allow-empty", task.commit)
        except WorkspaceError as error:
            raise Conflict("Integration failed. Preserve this tree and reconcile from its prior commit") from error
        if _read(target.path) != expected:
            raise WorkspaceError("Integrated contents differ from approved edits")
        target.files = expected
        target.commit = _git(target.path, "rev-parse", "HEAD")
        return target.commit

    def cleanup(self, tree: Tree) -> bool:
        """Quarantine anything unexpected. Never force a worktree removal."""
        try:
            self._check(tree)
            _git(self.repo, "worktree", "remove", str(tree.path))
        except (WorkspaceError, ValueError, OSError):
            return False
        del self.active[tree.path]
        (self.records / (tree.path.name + ".json")).unlink()
        return True
