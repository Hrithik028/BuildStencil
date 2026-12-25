import sqlite3
from contextlib import closing

import pytest

from buildstencil.staging import rehearse


PLAN = dict(from_version=1, columns=[dict(table="events", name="note", type="TEXT")])
WRITES = [dict(event_id=f"test-{i}", amount=i) for i in range(10)]


def source(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA user_version=1")
        db.execute("CREATE TABLE events(event_id TEXT PRIMARY KEY, amount INTEGER NOT NULL)")
        db.executemany("INSERT INTO events VALUES(?,?)", [("base-a", 2), ("base-b", 4)])


def test_staged_migration_and_rollback_reconcile_acknowledged_writes(tmp_path):
    db = tmp_path / "source.sqlite"
    source(db)
    report = rehearse(db, tmp_path / "run", PLAN, WRITES, fail_after=5)
    assert [stage["requests"] for stage in report["traffic"]] == [5, 25, 100]
    assert report["failed"] and report["active"] == "baseline"
    assert report["acknowledged"] == report["reconciled"] == 5
    assert report["source_rows"] == 7 and report["source_integrity"] == "ok"
    assert report["baseline_preserved"] and not report["production_evidence"]


def test_successful_candidate_and_invalid_plan_are_safe(tmp_path):
    db = tmp_path / "source.sqlite"
    source(db)
    report = rehearse(db, tmp_path / "ok", PLAN, WRITES)
    assert not report["failed"] and report["active"] == "candidate"
    assert report["acknowledged"] == 10 and report["source_rows"] == 2
    assert report["baseline_preserved"]
    with pytest.raises(ValueError):
        rehearse(db, tmp_path / "invalid", dict(PLAN, from_version=2), WRITES)


def test_conflicting_write_blocks_rollback(tmp_path):
    db = tmp_path / "source.sqlite"
    source(db)
    collision = [dict(event_id="base-a", amount=999)]
    with pytest.raises(ValueError, match="Conflicting acknowledged write"):
        rehearse(db, tmp_path / "conflict", PLAN, collision, fail_after=1)
