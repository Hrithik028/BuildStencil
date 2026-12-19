import sqlite3
from contextlib import closing

import pytest

from buildstencil.endurance import audit, sample, STEP, SLOTS


def test_stale_report_cannot_hide_gap_or_create_evidence(tmp_path):
    start = 1700000000
    with pytest.raises(sqlite3.OperationalError):
        audit(tmp_path)
    assert not list(tmp_path.iterdir())
    sample(tmp_path, lambda: start)
    report = tmp_path / "progress.json"
    report.write_text('{"status": "passed"}')
    assert audit(tmp_path, lambda: start + STEP + 600)["status"] == "running"
    late = audit(tmp_path, lambda: start + STEP + 601)
    assert late["issues"] == ["gap_exceeded"]
    stale = audit(tmp_path, lambda: start + 3 * STEP)
    assert stale["missed_slots"] == [1, 2]
    assert stale["checkpoints"] == 1 and stale["status"] == "incomplete"
    assert report.read_text() == '{"status": "passed"}'
    assert "clock_regression" in audit(tmp_path, lambda: start - 1)["issues"]


def test_final_evidence_survives_late_inspection_and_rejects_bad_records(tmp_path):
    start = 1700000000
    for i in range(SLOTS):
        sample(tmp_path, lambda: start + i * STEP)
    def inspect():
        return audit(tmp_path, lambda: start + 100 * STEP)
    assert inspect()["status"] == "passed"
    with closing(sqlite3.connect(tmp_path / "endurance.db")) as db, db:
        db.execute("UPDATE mission_schedule SET calls=1")
        db.commit()
        assert inspect()["issues"] == ["model_calls"]
        db.execute("UPDATE mission_events SET recorded_at=? WHERE operation='checkpoint'", (start,))
    assert "invalid_slots" in inspect()["issues"]
    assert inspect()["status"] == "incomplete"
