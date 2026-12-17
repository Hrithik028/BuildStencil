"""Copy a quiescent SQLite application into a new volume and apply additive changes."""
import json
from pathlib import Path
import re
import sqlite3
import sys
from contextlib import closing


def validate(plan):
    if (not isinstance(plan, dict) or set(plan) != {"from_version", "columns"}
            or type(plan["from_version"]) is not int or not 0 <= plan["from_version"] < 2147483647
            or not isinstance(plan["columns"], list) or not 1 <= len(plan["columns"]) <= 16):
        raise ValueError("Expected a schema version and 1 to 16 columns")
    for item in plan["columns"]:
        if (not isinstance(item, dict) or set(item) != {"table", "name", "type"}
                or item["type"] not in ("INTEGER", "REAL", "TEXT", "BLOB")
                or any(not isinstance(item[k], str) or not re.fullmatch("[a-z][a-z0-9_]{0,62}", item[k])
                       or item[k].startswith("sqlite_") for k in ("table", "name"))):
            raise ValueError("Invalid additive column")
    return plan


def migrate(source, target, plan):
    validate(plan)
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 128 * 1024**2:
        raise ValueError("Invalid source database")
    if any(Path(str(source) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Close and checkpoint the application before migration")
    if any(target.parent.iterdir()):
        raise ValueError("Destination must be empty")
    version = plan["from_version"]
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as old:
        old.execute("PRAGMA trusted_schema=OFF")
        if old.execute("PRAGMA user_version").fetchone()[0] != version:
            raise ValueError("Source schema version mismatch")
        pending = target.with_suffix(".pending")
        with closing(sqlite3.connect(pending)) as new:
            old.backup(new)
            new.execute("PRAGMA trusted_schema=OFF")
            new.execute("BEGIN IMMEDIATE")
            for item in plan["columns"]:
                new.execute('ALTER TABLE "{table}" ADD COLUMN "{name}" {type}'.format(**item))
            new.execute(f"PRAGMA user_version={version+1}")
            if new.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or new.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Database integrity check failed")
            new.commit()
        pending.rename(target)
    return version + 1


if __name__ == "__main__":
    print(migrate(Path("/source/app.sqlite"), Path("/data/app.sqlite"), json.load(sys.stdin)))
