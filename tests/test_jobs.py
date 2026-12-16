import json
from pathlib import Path
import sqlite3

import pytest

from buildstencil import projects, releases
from buildstencil.jobs import Queue
from buildstencil.missions import intake
from buildstencil.workflow import ReplayError
from tests.test_studio import API, BODY


def test_restart_stale_completion_and_idempotency(tmp_path):
    path = tmp_path / "jobs.db"
    now = [0]
    queue = Queue(path, "release", lambda: now[0])
    queue.submit("one", "abc")
    queue.submit("one", "abc")
    with pytest.raises(ValueError):
        queue.submit("one", "altered")
    with pytest.raises(ValueError):
        Queue(path, "other").submit("one", "abc")
    def slow(text):
        assert not queue.tick(str.upper)
        now[0] += 241
        assert Queue(path, "release", lambda: now[0]).tick(str.upper)
        return "stale"
    assert queue.tick(slow)
    assert queue.status("one")["output"] == "ABC"
    assert queue.status("one")["attempts"] == 2
    assert not queue.tick(slow)


def test_retry_bound_and_migration(tmp_path):
    path = tmp_path / "jobs.db"
    q = Queue(path, "release")
    q.submit("id", "abc")
    with sqlite3.connect(path) as db:
        db.execute("DROP INDEX job_state")
        db.execute("ALTER TABLE jobs DROP COLUMN error")
        db.execute("PRAGMA user_version=1")
    q = Queue(path, "release")
    def fail(text):
        raise ValueError("private")
    assert [q.tick(fail) for _ in range(4)] == [True, True, True, False]
    assert q.status("id")["status"] == "failed"
    assert q.status("id")["error"] == "ValueError"


def test_independent_challenge_blocks_release_and_replay(monkeypatch):
    extra = json.loads(Path("docs/examples/desk-challenge.json").read_text())
    args = intake(dict(BODY, challenge=extra))
    success = False
    reviews = []
    def verify(files, checks):
        return [dict(id="startup", passed=True)] + [
            dict(id=row["id"], passed=checks != extra or success) for row in checks]
    monkeypatch.setattr(projects, "verify_http_project", verify)
    monkeypatch.setattr(releases, "verify_http_project", verify)
    def review(*args):
        reviews.append(args[1])
        return dict(approved=True, explanation="ok")
    def build(**kw):
        return releases.verify_candidate({"app.py":"pass"}, args["contract"], review,
                                         challenge=extra, **kw)
    with pytest.raises(ReplayError, match="challenge failed"):
        build()
    assert not reviews
    success = True
    package = build()
    assert reviews == [API["checks"]]
    assert projects.load_project(package[0])[1]["plan"]["challenge"] == extra
    success = False
    with pytest.raises(ReplayError, match="challenge replay"):
        releases.replay_release(*package)
