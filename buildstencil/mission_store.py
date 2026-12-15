"""Atomic mission updates and append-only comparison history in the jobs database."""

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from buildstencil.missions import evaluate_snapshot, intake, text_field, validate_feedback


class Conflict(ValueError):
    """An idempotency key, mission revision or execution limit prevents this change."""


def _encode(data: dict) -> str:
    return json.dumps(data, allow_nan=False, separators=(",", ":"))


class MissionStore:
    def __init__(self, path: Path, *, clock=time.time):
        self.path = path
        self.clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS missions (
                    id TEXT PRIMARY KEY, brief TEXT NOT NULL, deadline REAL NOT NULL,
                    revision INTEGER NOT NULL, iterations INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active', recommendation TEXT,
                    lease_token TEXT, lease_until REAL
                );
                CREATE TABLE IF NOT EXISTS mission_events (
                    mission_id TEXT NOT NULL REFERENCES missions(id),
                    revision INTEGER NOT NULL, operation TEXT NOT NULL,
                    request_id TEXT NOT NULL, payload TEXT NOT NULL, response TEXT NOT NULL,
                    recorded_at REAL NOT NULL,
                    PRIMARY KEY (mission_id, revision),
                    UNIQUE (mission_id, operation, request_id)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS mission_creation_keys
                    ON mission_events(request_id) WHERE operation = 'create';
                CREATE TABLE IF NOT EXISTS mission_protocols (
                    mission_id TEXT NOT NULL REFERENCES missions(id),
                    protocol_id TEXT NOT NULL, definition TEXT NOT NULL,
                    PRIMARY KEY (mission_id, protocol_id)
                );
            """)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @staticmethod
    def _mission(db, mid):
        row = db.execute("SELECT * FROM missions WHERE id = ?", (mid,)).fetchone()
        if row is None:
            raise LookupError("Mission not found")
        return row

    @staticmethod
    def _retry(db, mid, operation, body):
        key = text_field(body.get("request_id"), "request_id", 128)
        row = db.execute(
            """SELECT payload, response FROM mission_events
               WHERE operation = ? AND request_id = ? AND (? IS NULL OR mission_id = ?)""",
            (operation, key, mid, mid),
        ).fetchone()
        if row is None:
            return None
        # Canonical JSON distinguishes false from 0 while ignoring key ordering.
        if json.dumps(json.loads(row["payload"]), sort_keys=True) != json.dumps(body, sort_keys=True):
            raise Conflict("Request ID already used with a different payload")
        return json.loads(row["response"])

    @staticmethod
    def _append(db, operation, body, response, now):
        db.execute(
            """INSERT INTO mission_events
               (mission_id, revision, operation, request_id, payload, response, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (response["id"], response["revision"], operation, body["request_id"],
             _encode(body), _encode(response), now),
        )

    @staticmethod
    def _freeze_protocol(db, mid, snapshot):
        policy = snapshot["policy"]
        definition = json.dumps(
            {"policy": policy, "hypotheses": snapshot["hypotheses"]},
            sort_keys=True, allow_nan=False,
        )
        existing = db.execute(
            "SELECT definition FROM mission_protocols WHERE mission_id = ? AND protocol_id = ?",
            (mid, policy["protocol_id"]),
        ).fetchone()
        if existing is None:
            db.execute(
                "INSERT INTO mission_protocols (mission_id, protocol_id, definition) VALUES (?, ?, ?)",
                (mid, policy["protocol_id"], definition),
            )
        elif existing["definition"] != definition:
            raise Conflict("Use a new protocol_id when changing a frozen comparison")

    def create(self, body: dict) -> dict:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = self._retry(db, None, "create", body)
            if prior:
                return prior
            brief = intake(body)
            mid, now = uuid4().hex, self.clock()
            deadline = now + brief["limits"]["timebox_hours"] * 3600
            db.execute("INSERT INTO missions (id, brief, deadline, revision) VALUES (?, ?, ?, 1)",
                       (mid, _encode(brief), deadline))
            response = {"id": mid, "revision": 1, "url": f"/missions/{mid}",
                        "deadline": deadline, "mode": "synthetic", **brief}
            self._append(db, "create", body, response, now)
            return response

    def record(self, mid: str, operation: str, body: dict) -> dict:
        if operation not in ("feedback", "advance"):
            raise ValueError("Unknown mission operation")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior = self._retry(db, mid, operation, body)
            if prior:
                return prior
            mission = self._mission(db, mid)
            if type(body.get("expected_revision")) is not int:
                raise ValueError("Supply an integer expected_revision")
            if body["expected_revision"] != mission["revision"]:
                raise Conflict("Mission revision changed. Reload before retrying")
            now = self.clock()
            revision = mission["revision"] + 1
            response = {"id": mid, "revision": revision}
            if operation == "feedback":
                validate_feedback(body)
                if mission["lease_token"] and (mission["lease_until"] or 0) > now:
                    raise Conflict("Pause the active step or retry feedback at its next checkpoint")
                db.execute("UPDATE missions SET revision = ? WHERE id = ?", (revision, mid))
            else:
                if body.keys() != {"request_id", "expected_revision", "snapshot"}:
                    raise ValueError("Provide request_id, expected_revision and snapshot")
                limits = json.loads(mission["brief"])["limits"]
                if mission["status"] != "active" or now >= mission["deadline"]:
                    raise Conflict("Mission is inactive or past its deadline")
                if mission["iterations"] >= limits["max_iterations"]:
                    raise Conflict("Iteration limit reached")
                if mission["lease_token"] and (mission["lease_until"] or 0) > now:
                    raise Conflict("Mission already has an active worker")
                result = evaluate_snapshot(body["snapshot"])
                if len(result["scores"]) - 1 > limits["max_candidates_per_experiment"]:
                    raise Conflict("Candidate limit reached")
                self._freeze_protocol(db, mid, body["snapshot"])
                response.update(result=result, iteration=mission["iterations"] + 1)
                db.execute(
                    """UPDATE missions SET revision = ?, iterations = iterations + 1,
                       lease_token = NULL, lease_until = NULL WHERE id = ?""", (revision, mid),
                )
            self._append(db, operation, body, response, now)
            return response

    def get(self, mid: str) -> dict:
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            mission = self._mission(db, mid)
            latest = db.execute(
                """SELECT payload, response, revision FROM mission_events
                   WHERE mission_id = ? AND operation = 'advance' ORDER BY revision DESC LIMIT 1""",
                (mid,),
            ).fetchone()
        brief = json.loads(mission["brief"])
        limits = brief["limits"]
        remaining = limits["max_iterations"] - mission["iterations"]
        status = mission["status"]
        if not remaining or self.clock() >= mission["deadline"]:
            status = "stopped"
        candidates = {}
        if latest:
            snapshot = json.loads(latest["payload"])["snapshot"]
            policy = snapshot["policy"]
            candidates = {name: {"version": version, "hypothesis": snapshot["hypotheses"][name]}
                          for name, version in policy["methods"].items() if name != policy["control"]}
        return {
            **brief, "id": mid, "mode": "synthetic", "revision": mission["revision"],
            "status": status, "deadline": mission["deadline"], "iterations": mission["iterations"],
            "phase": "compared" if latest else "intake",
            "protocol_id": policy["protocol_id"] if latest else None,
            "iterations_remaining": remaining, "candidates": candidates,
            "recommendation": mission["recommendation"],
            "last_comparison": json.loads(latest["response"]) if latest else None,
            "next_action": "submit_snapshot" if status == "active" else "review_history",
        }

    def timeline(self, mid: str, *, after: int = 0) -> dict:
        with closing(self.connect()) as db:
            self._mission(db, mid)
            rows = db.execute(
                """SELECT * FROM mission_events WHERE mission_id = ? AND revision > ?
                   ORDER BY revision LIMIT 21""", (mid, after),
            ).fetchall()
        events = [{"revision": row["revision"], "operation": row["operation"],
                   "recorded_at": row["recorded_at"], "input": json.loads(row["payload"]),
                   "response": json.loads(row["response"])} for row in rows[:20]]
        return {"events": events, "next_after": events[-1]["revision"] if len(rows) > 20 else None}
