from contextlib import closing
from pathlib import Path
import json
import os
import sqlite3
from zipfile import ZipFile

import pytest

from buildstencil.android import export, manifest
from buildstencil._migrate import migrate, validate


def test_apk_payload_and_permission_scope():
    xml = manifest("Carton Counter", "3"*64)
    assert "uses-permission" not in xml and "org.buildstencil.Main" in xml
    with pytest.raises(ValueError):
        manifest('"><injection', "3"*64)
    with ZipFile("artifacts/cartons.apk") as z:
        assert not z.testzip()
        assert "Content-Security-Policy" in z.read("assets/index.html").decode()
        assert z.read("classes.dex").startswith(b"dex\n")


@pytest.mark.skipif(os.getenv("BUILDSTENCIL_ANDROID_SMOKE") != "1", reason="Requires packaging image")
def test_export(tmp_path):
    result = export(Path("artifacts/adaptive/cb188152f738/A-2.zip"), "Carton Counter", tmp_path/"test.apk")
    assert result["widths"] == [320, 390] and result["signature_verified"]


def test_database_upgrade_and_failure_isolation(tmp_path):
    plan = json.loads(Path("docs/examples/tickets-v2.json").read_text())
    source = tmp_path / "source.sqlite"
    with closing(sqlite3.connect(source)) as db:
        db.executescript("CREATE TABLE tickets(key TEXT PRIMARY KEY); INSERT INTO tickets VALUES('one'); PRAGMA user_version=1;")
    before = source.read_bytes()
    for name in ("fail", "ok"):
        (tmp_path / name).mkdir()
    with pytest.raises(sqlite3.OperationalError):
        migrate(source, tmp_path/"fail"/"app.sqlite", dict(plan, columns=plan["columns"]*2))
    assert not (tmp_path/"fail"/"app.sqlite").exists()
    target = tmp_path/"ok"/"app.sqlite"
    assert migrate(source, target, plan) == 2
    assert source.read_bytes() == before
    with closing(sqlite3.connect(target)) as db:
        assert db.execute("SELECT key,note FROM tickets").fetchall() == [("one", None)]
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    with pytest.raises(ValueError):
        migrate(source, target, plan)
    with pytest.raises(ValueError):
        validate(dict(plan, columns=[dict(table="tickets", name='x";', type="TEXT")]))
