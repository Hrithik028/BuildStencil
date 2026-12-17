import json
from pathlib import Path

import pytest

from buildstencil.backup import backup, restore
from buildstencil.mission_store import MissionStore
from buildstencil.missions import intake
from buildstencil.runtimes import detect_runtime, sandbox_storage
from buildstencil.studio import strategy_for
from buildstencil.worktrees import Workspace, _git


def test_backup_restores_git_and_rejects_corruption(tmp_path):
    store = MissionStore(tmp_path / "live" / "missions.db")
    mid = store.create(dict(problem="Count tickets", request_id="start"))["id"]
    ws = Workspace(store.path.parent / "products" / mid, {"app.py": "pass"})
    task = ws.checkout("test", ws.base)
    sha = ws.commit(task, {"app.py":"print(3)"}, ["app.py"])
    path = tmp_path / "snapshot"
    with pytest.raises(ValueError, match="pending"):
        backup(store.path, path)
    assert ws.cleanup(task)
    digest = backup(store.path, path)
    db = restore(path, tmp_path / "recovered", digest)
    assert MissionStore(db).get(mid) == store.get(mid)
    recovered = Workspace(db.parent / "products" / mid, base_commit=sha)
    assert _git(recovered.repo, "show", sha + ":app.py") == "print(3)"
    with pytest.raises(FileExistsError):
        restore(path, db.parent, digest)
    with pytest.raises(ValueError, match="manifest"):
        restore(path, tmp_path / "wrong", "wrong")
    (path / "missions.db").write_bytes(b"broken")
    with pytest.raises(ValueError, match="digest"):
        restore(path, tmp_path / "wrong", digest)
    assert not (tmp_path / "wrong").exists()


def test_sqlite_scope():
    body = json.loads(Path("docs/examples/tickets.json").read_text())
    assert strategy_for(intake(body))["runtime"] == "sqlite"
    assert strategy_for(intake(dict(body, constraints=["No Python"])))["route"] == "unsupported"
    assert detect_runtime({"app.py":"pass","storage.txt":"stencil-sqlite-v1"}) == "sqlite"
    assert "noexec" in sandbox_storage("sqlite")[1]
    assert not sandbox_storage("python")
