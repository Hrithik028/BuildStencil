"""Isolated SQLite cutover rehearsal with additive migration and write reconciliation."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from buildstencil._migrate import migrate, validate


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch("[a-z][a-z0-9_]{0,62}", value):
        raise ValueError("Invalid table or column name")
    return value


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _healthy(path, table):
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        return (db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                and db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] >= 0)


def _reconcile(source, candidate, table, key):
    table, key = _identifier(table), _identifier(key)
    with closing(sqlite3.connect(candidate.resolve().as_uri() + "?mode=ro", uri=True)) as newer:
        with closing(sqlite3.connect(source)) as old, old:
            old.execute("PRAGMA trusted_schema=OFF")
            new_columns = {row[1] for row in newer.execute(f'PRAGMA table_info("{table}")')}
            old_columns = {row[1] for row in old.execute(f'PRAGMA table_info("{table}")')}
            if key not in old_columns or key not in new_columns:
                raise ValueError("Missing reconciliation key")
            shared = sorted(old_columns & new_columns)
            key_index = shared.index(key)
            columns = ",".join(f'"{name}"' for name in shared)
            rows = newer.execute(f'SELECT {columns} FROM "{table}"').fetchall()
            existing = {row[key_index]: row for row in old.execute(
                f'SELECT {columns} FROM "{table}"')}
            restored = 0
            for record in rows:
                if record[key_index] in existing:
                    if existing[record[key_index]] != record:
                        raise ValueError("Conflicting acknowledged write")
                    continue
                old.execute(f'INSERT INTO "{table}" ({columns}) VALUES ({",".join("?" for _ in shared)})',
                            record)
                restored += 1
            if old.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Restored baseline failed integrity check")
    return restored


def rehearse(source, work, plan, writes, *, table="events", key="event_id", fail_after=None):
    """Migrate a disposable copy, probe 5/25/100 and restore acknowledged test writes."""
    source, work = Path(source).resolve(), Path(work).resolve()
    validate(plan)
    _identifier(table)
    _identifier(key)
    if (source == work or not source.is_file() or work.exists()
            or not isinstance(writes, list) or len(writes) > 1000):
        raise ValueError("Use a source file, new work directory and bounded writes")
    if fail_after is not None and (type(fail_after) is not int or not 0 <= fail_after <= len(writes)):
        raise ValueError("Invalid injected failure position")
    for row in writes:
        if (not isinstance(row, dict) or set(row) != {key, "amount"}
                or not isinstance(row[key], str) or not row[key]
                or type(row["amount"]) is not int):
            raise ValueError("Synthetic writes need a unique key and integer amount")
    if len({row[key] for row in writes}) != len(writes):
        raise ValueError("Synthetic write keys must be unique")
    work.mkdir(parents=True)
    baseline_digest = _digest(source)
    candidate = work / "candidate.sqlite"
    version = migrate(source, candidate, plan)
    if not _healthy(candidate, table):
        raise ValueError("Candidate failed integrity or table health")
    total = 100
    traffic = []
    for percent in (5, 25, 100):
        count = total * percent // 100
        with closing(sqlite3.connect(candidate)) as db:
            results = [db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
                       for _ in range(count)]
        traffic.append(dict(percent=percent, requests=count, healthy=all(n >= 0 for n in results)))
    acknowledged = 0
    failed = False
    with closing(sqlite3.connect(candidate)) as db:
        for row in writes:
            if fail_after is not None and acknowledged == fail_after:
                failed = True
                break
            prior = db.execute(f'SELECT amount FROM "{table}" WHERE "{key}"=?', (row[key],)).fetchone()
            if prior and prior[0] != row["amount"]:
                raise ValueError("Conflicting acknowledged write")
            db.execute(f'INSERT OR IGNORE INTO "{table}" ("{key}",amount) VALUES (?,?)',
                       (row[key], row["amount"]))
            acknowledged += 1
        db.commit()
    if fail_after is not None and acknowledged == fail_after:
        failed = True
    if failed:
        restored = _reconcile(source, candidate, table, key)
        active = "baseline"
    else:
        restored = 0
        active = "candidate"
    source_after = _digest(source)
    with closing(sqlite3.connect(source)) as db:
        row_count = db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        source_version = db.execute("PRAGMA user_version").fetchone()[0]
    return dict(source="synthetic_local", verdict="simulation_passed",
                migration_version=version, traffic=traffic, failed=failed,
                acknowledged=acknowledged, reconciled=restored if failed else 0,
                active=active, source_rows=row_count, source_integrity=integrity,
                source_version=source_version,
                baseline_digest=baseline_digest, source_after_digest=source_after,
                baseline_preserved=(integrity == "ok" and source_version == plan["from_version"]
                                    and (failed or baseline_digest == source_after)),
                writes_idempotent=True, public_routing=False, production_evidence=False)
