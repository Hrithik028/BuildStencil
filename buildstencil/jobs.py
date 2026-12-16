"""Durable, digest-bound offline jobs for verified Python tools."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from buildstencil.containers import ContainerError, docker, PYTHON_IMAGE, RUN_OPTIONS, verify_http_project
from buildstencil.projects import checks_passed, load_project
from buildstencil.releases import replay_release, sha


PROBE = """
import json, sys, urllib.request
req = urllib.request.Request('http://127.0.0.1:8000/run', sys.stdin.buffer.read(),
                             {'Content-Type':'application/json'})
with urllib.request.urlopen(req, timeout=4) as response:
    data = json.loads(response.read(65537))
    assert response.status == 200 and isinstance(data['output'], str)
    print(json.dumps(data['output']))
"""


def tool(archive, proof):
    if proof.get("kind") != "api" or not proof["review"]["approved"]:
        raise ValueError("Requires a reviewed tool")
    replay_release(archive, proof)
    files, report = load_project(archive)
    if "tool.py" not in files or proof["runtime"] != "python":
        raise ValueError("Expected a Python tool")
    checks = report["plan"]["checks"]

    def run(text):
        outputs = []

        def invoke(container):
            name = "stencil-job-" + uuid4().hex
            try:
                result = docker("run", *RUN_OPTIONS, "--interactive", "--name", name,
                                "--network", "container:" + container, PYTHON_IMAGE,
                                "python", "-I", "-c", PROBE, input_text=json.dumps({"input": text}))
                if result.returncode:
                    raise ContainerError("Tool probe failed")
                value = json.loads(result.stdout)
                if not isinstance(value, str) or len(value.encode()) > 8192:
                    raise ValueError("Invalid tool response")
                outputs.append(value)
            finally:
                docker("rm", "--force", name, timeout=5)

        results = verify_http_project(files, checks, browser=invoke)
        if not checks_passed(results, checks) or len(outputs) != 1:
            raise ContainerError("Release checks failed")
        return outputs[0]
    return run


class Queue:
    def __init__(self, path, digest, clock=time.time):
        self.path, self.digest, self.clock = path, digest, clock
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                    raise ValueError("Use a dedicated jobs database")
                db.execute("""CREATE TABLE jobs (
                    id TEXT PRIMARY KEY, digest TEXT NOT NULL, input TEXT NOT NULL,
                    status TEXT NOT NULL, output TEXT, attempts INTEGER NOT NULL DEFAULT 0,
                    token TEXT, expires REAL)""")
                db.execute("PRAGMA user_version=1")
                version = 1
            if version == 1:
                db.execute("ALTER TABLE jobs ADD COLUMN error TEXT")
                db.execute("CREATE INDEX job_state ON jobs(digest,status,expires)")
                db.execute("PRAGMA user_version=2")
            elif version != 2:
                raise ValueError("Unsupported jobs database version")

    def submit(self, key, text):
        if not key.strip() or len(key) > 128 or len(json.dumps({"input": text})) > 8192:
            raise ValueError("Invalid job size or ID")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO jobs(id,digest,input,status) VALUES(?,?,?,'queued')",
                       (key, self.digest, text))
            if db.execute("SELECT digest,input FROM jobs WHERE id=?", (key,)).fetchone() != (self.digest, text):
                raise ValueError("Job ID already used with another release or input")

    def status(self, key):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT id,digest,status,attempts,output,error FROM jobs WHERE id=? AND digest=?",
                             (key, self.digest)).fetchone()
            if not row:
                raise ValueError("Unknown job for this release")
            return dict(row)

    def tick(self, run):
        token = uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            db.execute("""UPDATE jobs SET status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,
                       token=NULL, expires=NULL, error='expired' WHERE digest=? AND status='running'
                       AND expires<=?""", (self.digest, now))
            row = db.execute("""SELECT id,input,attempts FROM jobs WHERE digest=? AND status='queued'
                              ORDER BY attempts,rowid LIMIT 1""", (self.digest,)).fetchone()
            if not row:
                return False
            key, text, attempts = row
            db.execute("""UPDATE jobs SET status='running', attempts=attempts+1, token=?, expires=?
                          WHERE id=?""", (token, now+240, key))
        try:
            output, state, error = run(text), "done", None
        except (OSError, ValueError, ContainerError) as exc:
            output, state, error = None, "failed" if attempts >= 2 else "queued", type(exc).__name__
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""UPDATE jobs SET status=?,output=?,error=?,token=NULL,expires=NULL
                          WHERE id=? AND token=? AND expires>?""", (state, output, error, key, token, self.clock()))
        return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    parser.add_argument("release", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--submit", metavar="ID")
    action.add_argument("--status", metavar="ID")
    action.add_argument("--work", type=int, metavar="MAX_ATTEMPTS")
    args = parser.parse_args()
    archive = args.release.read_bytes()
    queue = Queue(args.db, sha(archive))
    if args.submit is not None:
        import sys
        queue.submit(args.submit, sys.stdin.read(8193))
    elif args.status is not None:
        print(json.dumps(queue.status(args.status), indent=2))
    else:
        if not 1 <= args.work <= 100:
            parser.error("Choose 1 to 100 attempts")
        run = tool(archive, json.loads(args.release.with_suffix(".json").read_text(encoding="utf8")))
        for _ in range(args.work):
            if not queue.tick(run):
                break
