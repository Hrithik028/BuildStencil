"""A durable local scheduler. Handlers run outside SQLite transactions.

Only explicitly scheduled missions run. Call lease.reserve() before each external
call, lease.check() before side effects, and lease.on_cancel(process.terminate)
when a subprocess starts. An interrupted side effect requires an owner decision.
"""

import json
import logging
from contextlib import closing, contextmanager
from threading import Event, Lock, Thread
from uuid import uuid4

from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.missions import text_field
from buildstencil.research import digest


LOGGER = logging.getLogger(__name__)


class Lease:
    def __init__(self, scheduler, row, token, deadline):
        self.scheduler = scheduler
        self.mid = row["id"]
        self.token = token
        self.deadline = deadline
        self.revision = row["revision"]
        self.brief = json.loads(row["brief"])
        self.cancelled = Event()
        self._lock = Lock()
        self._callbacks = []

    def on_cancel(self, callback):
        with self._lock:
            if not self.cancelled.is_set():
                self._callbacks.append(callback)
                return
        callback()

    def _cancel(self):
        with self._lock:
            self.cancelled.set()
            callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            try:
                callback()
            except Exception:
                LOGGER.exception("Unable to stop a mission process for %s", self.mid)

    def _current(self, db):
        mission = self.scheduler.store._mission(db, self.mid)
        if (self.cancelled.is_set() or mission["status"] != "active"
                or self.scheduler.store.clock() >= self.deadline
                or mission["lease_token"] != self.token or mission["revision"] != self.revision):
            raise Conflict("Mission lease is stale")
        return mission

    def check(self):
        with closing(self.scheduler.store.connect()) as db:
            self._current(db)

    def reserve(self, calls=1, *, review=False, downloads=0, disk_bytes=0):
        """Commit charges before dispatch. Keep the review allowance untouched by builds."""
        if any(type(n) is not int or n < 0 for n in (calls, downloads, disk_bytes)):
            raise ValueError("Invalid reservation")
        with self.scheduler._write() as db:
            self._current(db)
            row = self.scheduler._schedule(db, self.mid)
            total = self.brief["limits"]["max_agent_calls"]
            held = 0 if review else row["review_reserve"]
            if row["calls"] + calls + held > total:
                raise Conflict("Agent call budget exhausted or reserved for review")
            if row["downloads"] + downloads > row["max_downloads"]:
                raise Conflict("Download allowance exhausted")
            if row["disk_bytes"] + disk_bytes > row["max_disk_bytes"]:
                raise Conflict("Workspace allowance exhausted")
            db.execute("""UPDATE mission_schedule SET calls=calls+?, downloads=downloads+?,
                          disk_bytes=disk_bytes+? WHERE mid=?""", (calls, downloads, disk_bytes, self.mid))


class Scheduler:
    def __init__(self, missions: MissionStore, *, lease_seconds=600, max_attempts=3):
        if lease_seconds <= 0 or max_attempts <= 0:
            raise ValueError("Lease and attempt limits must be positive")
        self.store = missions
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self._stop = Event()
        self._workers = []
        self._worker = None
        self._watchdog = None
        self._heartbeat_thread = None
        self._active = {}
        self._lock = Lock()
        self.instance_id = uuid4().hex
        with closing(missions.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS mission_schedule (
                    mid TEXT PRIMARY KEY REFERENCES missions(id),
                    next_at REAL, next_action TEXT NOT NULL,
                    last_seen INTEGER NOT NULL DEFAULT 0,
                    stagnant INTEGER NOT NULL DEFAULT 0,
                    calls INTEGER NOT NULL DEFAULT 0, downloads INTEGER NOT NULL DEFAULT 0,
                    disk_bytes INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
                    review_reserve INTEGER NOT NULL DEFAULT 2,
                    max_downloads INTEGER NOT NULL DEFAULT 32,
                    max_disk_bytes INTEGER NOT NULL DEFAULT 104857600
                );
                CREATE INDEX IF NOT EXISTS mission_due ON mission_schedule(next_at);
                CREATE TABLE IF NOT EXISTS mission_attempt (
                    mid TEXT PRIMARY KEY REFERENCES missions(id), token TEXT NOT NULL,
                    revision INTEGER NOT NULL, stage TEXT NOT NULL, result TEXT, checksum TEXT
                );
                CREATE TABLE IF NOT EXISTS scheduler_config (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    max_concurrency INTEGER NOT NULL CHECK(max_concurrency BETWEEN 1 AND 32)
                );
                INSERT OR IGNORE INTO scheduler_config(id,max_concurrency) VALUES(1,2);
                CREATE TABLE IF NOT EXISTS scheduler_instances (
                    id TEXT PRIMARY KEY, state TEXT NOT NULL, started_at REAL NOT NULL,
                    heartbeat_at REAL NOT NULL, workers INTEGER NOT NULL
                );
            """)

    @contextmanager
    def _write(self):
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _schedule(db, mid):
        return db.execute("SELECT * FROM mission_schedule WHERE mid=?", (mid,)).fetchone()

    def capacity(self):
        with closing(self.store.connect()) as db:
            return db.execute("SELECT max_concurrency FROM scheduler_config WHERE id=1").fetchone()[0]

    def set_capacity(self, limit):
        if type(limit) is not int or not 1 <= limit <= 32:
            raise ValueError("Scheduler capacity must be from 1 to 32")
        with self._write() as db:
            active = db.execute("SELECT count(*) FROM missions WHERE lease_token IS NOT NULL "
                                "AND lease_until>?", (self.store.clock(),)).fetchone()[0]
            if limit < active:
                raise Conflict("Capacity cannot be lower than active leases")
            db.execute("UPDATE scheduler_config SET max_concurrency=? WHERE id=1", (limit,))

    def health(self, stale_after=30):
        now = self.store.clock()
        with closing(self.store.connect()) as db:
            db.execute("BEGIN")
            capacity = db.execute("SELECT max_concurrency FROM scheduler_config WHERE id=1").fetchone()[0]
            rows = db.execute("SELECT state,started_at,heartbeat_at,workers FROM scheduler_instances").fetchall()
            active = db.execute("SELECT count(*) FROM missions WHERE lease_token IS NOT NULL "
                                "AND lease_until>?", (now,)).fetchone()[0]
            next_due = db.execute("SELECT min(next_at) FROM mission_schedule WHERE next_at IS NOT NULL").fetchone()[0]
        stale = sum(row["state"] == "running" and now - row["heartbeat_at"] > stale_after for row in rows)
        running = sum(row["state"] == "running" and now - row["heartbeat_at"] <= stale_after for row in rows)
        return dict(state="healthy" if running and not stale else "degraded" if stale else "stopped",
                    running_instances=running, stale_instances=stale, active_leases=active,
                    capacity=capacity, next_due=next_due,
                    last_heartbeat=max((row["heartbeat_at"] for row in rows), default=None))

    def _pulse(self, workers, state="running"):
        now = self.store.clock()
        with self._write() as db:
            db.execute("""INSERT INTO scheduler_instances(id,state,started_at,heartbeat_at,workers)
                          VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                          state=excluded.state, heartbeat_at=excluded.heartbeat_at, workers=excluded.workers""",
                       (self.instance_id, state, now, now, workers))

    def action(self, mid, body):
        kind = body.get("action")
        if kind not in ("schedule", "pause", "resume", "cancel", "withdraw"):
            raise ValueError("Unknown mission action")
        with self._write() as db:
            prior = self.store._retry(db, mid, "action", body)
            if prior:
                return prior
            mission = self.store._mission(db, mid)
            if type(body.get("expected_revision")) is not int:
                raise ValueError("Supply expected_revision")
            if mission["revision"] != body["expected_revision"]:
                raise Conflict("Reload mission revision")
            reason = text_field(body.get("reason", kind), "reason")
            now = self.store.clock()
            current = mission["status"]
            if kind != "withdraw" and (mission["deadline"] <= now or current in ("stopped", "completed")):
                raise Conflict("Mission has ended")
            existing = self._schedule(db, mid)
            if kind == "schedule" and (existing or current != "active"):
                raise Conflict("Mission already scheduled or inactive")
            if kind == "resume" and current not in ("paused", "waiting_for_input"):
                raise Conflict("Only paused or waiting missions can resume")
            status = {"schedule": "active", "pause": "paused", "cancel": "stopped",
                      "resume": "active", "withdraw": current}[kind]
            if kind == "schedule":
                brief = json.loads(mission["brief"])
                limits = brief["limits"]
                reserve = body.get("review_reserve", 0 if brief.get("profile") == "discovery"
                                   else min(2, limits["max_agent_calls"]))
                downloads = body.get("max_downloads", 32)
                disk = body.get("max_disk_bytes", 104857600)
                if any(type(n) is not int or not 0 <= n <= 2**40 for n in (reserve, downloads, disk)):
                    raise ValueError("Invalid schedule allowance")
                if reserve > limits["max_agent_calls"]:
                    raise ValueError("Review allowance exceeds call limit")
                db.execute("""INSERT INTO mission_schedule
                              (mid,next_at,next_action,review_reserve,max_downloads,max_disk_bytes)
                              VALUES (?,?,'scheduled',?,?,?)""", (mid, now, reserve, downloads, disk))
            elif kind in ("resume", "pause", "cancel"):
                db.execute("""UPDATE mission_schedule SET next_at=?, next_action=?,
                              stagnant=0, attempts=0 WHERE mid=?""",
                           (now if kind == "resume" else None, reason, mid))
            recommendation = None if kind == "withdraw" else mission["recommendation"]
            db.execute("""UPDATE missions SET status=?, recommendation=?, revision=revision+1,
                          lease_token=NULL, lease_until=NULL WHERE id=?""", (status, recommendation, mid))
            response = {"id": mid, "revision": mission["revision"] + 1, "status": status,
                        "recommendation": recommendation, "action": kind}
            self.store._append(db, "action", body, response, now)
        self._stop_lease(mission["lease_token"])
        return response

    def status(self, mid):
        with closing(self.store.connect()) as db:
            db.execute("BEGIN")
            mission = self.store._mission(db, mid)
            row = self._schedule(db, mid)
            limit = json.loads(mission["brief"])["limits"]["max_agent_calls"]
            now = self.store.clock()
            ended = now >= mission["deadline"] or mission["status"] == "stopped"
            return {
                "status": "stopped" if ended else mission["status"],
                "scheduled": bool(row), "remaining_calls": limit - (row["calls"] if row else 0),
                "calls": row["calls"] if row else 0, "downloads": row["downloads"] if row else 0,
                "disk_bytes": row["disk_bytes"] if row else 0,
                "next_at": row["next_at"] if row and not ended else None,
                "active": not ended and (mission["lease_until"] or 0) > now,
                "next_action": "review_history" if ended else (row["next_action"] if row else "manual"),
            }

    def _stop_lease(self, token):
        with self._lock:
            lease = self._active.get(token)
        if lease:
            lease._cancel()

    def _checkpoint(self, db, row, status, action, now, payload):
        mid, rev = row["id"], row["revision"] + 1
        response = {"id": mid, "revision": rev, "status": status, "next_action": action, **payload}
        self.store._append(db, "checkpoint", {"request_id": uuid4().hex}, response, now)
        db.execute("""UPDATE missions SET status=?, lease_token=NULL, lease_until=NULL,
                      revision=? WHERE id=?""", (status, rev, mid))
        db.execute("""UPDATE mission_schedule SET next_action=?, last_seen=?,
                      next_at=CASE WHEN ?='active' THEN next_at ELSE NULL END WHERE mid=?""",
                   (action, rev, status, mid))
        return response

    def recover(self):
        """Retry opted-in interrupted work only after its coordinator has exited."""
        from buildstencil.recovery import idle
        now = self.store.clock()
        revoked = []
        with self._write() as db:
            rows = db.execute("""SELECT m.* FROM missions m JOIN mission_schedule s ON s.mid=m.id
                                 WHERE status NOT IN ('stopped','completed')
                                 AND (deadline<=? OR (lease_token IS NOT NULL AND lease_until<=?))""",
                              (now, now)).fetchall()
            for row in rows:
                revoked.append(row["lease_token"])
                expired = row["deadline"] <= now
                attempt = db.execute("SELECT * FROM mission_attempt WHERE mid=? AND token=?",
                                     (row["id"], row["lease_token"])).fetchone()
                if not expired and attempt and attempt["stage"] == "reviewed":
                    if idle(self.store, row["id"]):
                        try:
                            details = json.loads(attempt["result"])
                            if (attempt["revision"] != row["revision"] or
                                    digest(details) != attempt["checksum"]):
                                raise ValueError("Invalid attempt")
                            from buildstencil.releases import Releases
                            for version, build in details.get("builds", {}).items():
                                if build.get("status") == "verified" and (
                                        not build.get("digest") or
                                        Releases.digest(db, row["id"], version) != build["digest"]):
                                    raise ValueError("Invalid artifact")
                        except (ValueError, TypeError, AttributeError, KeyError):
                            self._checkpoint(db, row, "paused", "inspect damaged attempt", now, {})
                        else:
                            self._finish(db, row, details, now)
                        continue
                if (not expired and json.loads(row["brief"]).get("auto_recover")
                        and (not attempt or attempt["stage"] in ("reserved", "dispatched"))
                        and self._schedule(db, row["id"])["attempts"] < self.max_attempts
                        and idle(self.store, row["id"])):
                    self._checkpoint(db, row, "active", "retry interrupted mission", now,
                                     {"reason": "lease_expired", "retry": True})
                    db.execute("UPDATE mission_schedule SET next_at=? WHERE mid=?", (now, row["id"]))
                    continue
                self._checkpoint(db, row, "stopped" if expired else "paused",
                                 "deadline" if expired else "inspect interrupted work before resume",
                                 now, {"reason": "deadline" if expired else "lease_expired"})
        for token in revoked:
            self._stop_lease(token)
        return len(rows)

    def claim(self):
        self.recover()
        with self._write() as db:
            now = self.store.clock()
            capacity = db.execute("SELECT max_concurrency FROM scheduler_config WHERE id=1").fetchone()[0]
            active = db.execute("SELECT count(*) FROM missions WHERE lease_token IS NOT NULL "
                                "AND lease_until>?", (now,)).fetchone()[0]
            if active >= capacity:
                return None
            row = db.execute("""SELECT m.*, s.last_seen, s.next_at, s.calls, s.attempts,
                                s.review_reserve FROM missions m JOIN mission_schedule s ON m.id=s.mid
                                WHERE m.status IN ('active','waiting_for_input')
                                AND m.deadline>? AND m.lease_token IS NULL
                                AND (s.next_at<=? OR EXISTS (
                                    SELECT 1 FROM mission_events e WHERE e.mission_id=m.id
                                    AND e.revision>s.last_seen AND (e.operation IN ('feedback','advance')
                                        OR (json_extract(m.brief,'$.profile') IN ('adaptive','studio')
                                            AND e.operation LIKE 'trial/%'
                                            AND json_extract(e.response,'$.result.source')='observed'
                                            AND json_extract(e.response,'$.result.decision')!='unknown'))
                                )) ORDER BY coalesce(s.next_at,0), m.id LIMIT 1""", (now, now)).fetchone()
            if not row:
                return None
            limits = json.loads(row["brief"])["limits"]
            if row["iterations"] >= limits["max_iterations"] or row["calls"] >= limits["max_agent_calls"]:
                self._checkpoint(db, row, "stopped", "budget exhausted", now, {})
                return None
            if row["attempts"] >= self.max_attempts:
                self._checkpoint(db, row, "paused", "attempt limit", now, {})
                return None
            deadline = min(row["deadline"], now + self.lease_seconds)
            token = uuid4().hex
            db.execute("""UPDATE missions SET status='active', lease_token=?, lease_until=?
                          WHERE id=?""", (token, deadline, row["id"]))
            db.execute("UPDATE mission_schedule SET attempts=attempts+1 WHERE mid=?", (row["id"],))
            if json.loads(row["brief"]).get("auto_recover"):
                db.execute("INSERT OR REPLACE INTO mission_attempt VALUES (?,?,?,'reserved',NULL,NULL)",
                           (row["id"], token, row["revision"]))
            return Lease(self, row, token, deadline)

    def stage(self, lease, stage, details=None):
        if stage not in ("dispatched", "external_write", "reviewed"):
            raise ValueError("Unknown attempt stage")
        if stage == "reviewed" and (not isinstance(details, dict) or not isinstance(details.get("next_action"), str)):
            raise ValueError("Incomplete attempt")
        with self._write() as db:
            lease._current(db)
            row = db.execute("SELECT stage FROM mission_attempt WHERE mid=? AND token=?",
                             (lease.mid, lease.token)).fetchone()
            allowed = {"reserved": {"dispatched"},
                       "dispatched": {"external_write", "reviewed"},
                       "external_write": {"reviewed"}}
            if not row or stage not in allowed.get(row["stage"], set()):
                raise Conflict("Invalid attempt transition")
            serialized = json.dumps(details, allow_nan=False)
            db.execute("UPDATE mission_attempt SET stage=?, result=?, checksum=? WHERE mid=? AND token=?",
                       (stage, serialized, digest(details), lease.mid, lease.token))

    def finish(self, lease, details):
        if not isinstance(details, dict) or not isinstance(details.get("next_action"), str):
            raise ValueError("Scheduled result needs next_action")
        with self._write() as db:
            mission = lease._current(db)
            return self._finish(db, mission, details, self.store.clock())

    def _finish(self, db, mission, details, now):
        row = self._schedule(db, mission["id"])
        limits = json.loads(mission["brief"])["limits"]
        stagnant = 0 if details.get("progress") else row["stagnant"] + 1
        action = text_field(details["next_action"], "next_action")
        status = "active"
        if details.get("completed"):
            status = "completed"
        elif details.get("waiting"):
            status = "waiting_for_input"
        elif stagnant >= 2:
            status, action = "paused", "two iterations without benefit, review evidence"
        elif mission["iterations"] + 1 >= limits["max_iterations"] or row["calls"] >= limits["max_agent_calls"]:
            status, action = "stopped", "budget exhausted"
        db.execute("UPDATE missions SET iterations=iterations+1 WHERE id=?", (mission["id"],))
        db.execute("""UPDATE mission_schedule SET next_at=?, stagnant=?, attempts=0 WHERE mid=?""",
                   (now + limits["cadence_hours"] * 3600, stagnant, mission["id"]))
        db.execute("DELETE FROM mission_attempt WHERE mid=?", (mission["id"],))
        return self._checkpoint(db, mission, status, action, now, {"details": details})

    def tick(self, handler):
        lease = self.claim()
        if lease is None:
            return None
        with self._lock:
            self._active[lease.token] = lease
        try:
            lease.check()
            if lease.brief.get("auto_recover"):
                from buildstencil.recovery import exclusive
                with exclusive(self.store, lease.mid):
                    lease.check()
                    self.stage(lease, "dispatched")
                    details = handler(lease)
                    self.stage(lease, "reviewed", details)
                    return self.finish(lease, details)
            return self.finish(lease, handler(lease))
        except Exception as exc:
            lease._cancel()
            with self._write() as db:
                mission = self.store._mission(db, lease.mid)
                if mission["lease_token"] == lease.token:
                    now = self.store.clock()
                    expired = now >= mission["deadline"]
                    return self._checkpoint(
                        db, mission, "stopped" if expired else "paused",
                        "deadline" if expired else "review interrupted task before resuming",
                        now, {"error": type(exc).__name__},
                    )
            return None
        finally:
            with self._lock:
                self._active.pop(lease.token, None)

    def start(self, handler, interval=1.0, workers=2):
        if self._workers:
            raise Conflict("Scheduler already started")
        if type(workers) is not int or not 1 <= workers <= self.capacity():
            raise ValueError("Worker count must fit scheduler capacity")

        def run(callback):
            while not self._stop.is_set():
                try:
                    callback()
                except Exception:
                    LOGGER.exception("Scheduler step failed")
                self._stop.wait(interval)

        self._workers = [Thread(target=run, args=(lambda: self.tick(handler),),
                                daemon=True, name=f"buildstencil-scheduler-{i + 1}")
                         for i in range(workers)]
        self._worker = self._workers[0]
        self._watchdog = Thread(target=run, args=(self.recover,), daemon=True)
        def pulse():
            period = max(0.1, min(interval, 5))
            while not self._stop.is_set():
                self._pulse(workers)
                self._stop.wait(period)
            self._pulse(0, "stopped")
        self._pulse(workers)
        self._heartbeat_thread = Thread(target=pulse, daemon=True, name="buildstencil-heartbeat")
        for worker in self._workers:
            worker.start()
        self._watchdog.start()
        self._heartbeat_thread.start()

    def close(self):
        self._stop.set()
        with self._lock:
            active = list(self._active.values())
        for lease in active:
            lease._cancel()
        for thread in (*self._workers, self._watchdog, self._heartbeat_thread):
            if thread:
                thread.join(timeout=2)
