"""A disposable local service and test doubles only. No participant observations."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from buildstencil.releases import sha
from buildstencil.service import BuildStencilServer, JobStore
from fieldkit import observer
from fieldkit.launch import register, check_slot
from fieldkit.fieldkit import INSTRUCTIONS, METHODS, TYPES, cases, digest, field, key, practice


def tasks():
    rows = cases(11023)
    return {"cases": rows, "answers": {name: key(group) for name, group in rows.items()},
            "control_instructions": INSTRUCTIONS}


def pending(manifest, participant, folder, action="finish"):
    method = manifest["allocation"][participant]["method"]
    archive, preview = None, ""
    if method != "manual":
        archive = folder / (method + ".zip")
        archive.write_bytes(method.encode())  # Dummy binding, no actual web session.
        preview = "http://127.0.0.1:9999"
    session = field(manifest, participant, preview, archive)
    session.act("start", {"consent": True})
    session.act(action, {"answer": "none"})
    return session.record


class FileChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.manifest = dict(tasks(), protocol_id="fixture", source="observed",
                             lock_digest=digest(b"testing"),
                             bindings={m: digest(m.encode()) for m in METHODS},
                             allocation={m + c: {"method": m, "case_id": c} for m in METHODS for c in TYPES})
        self.record = pending(self.manifest, "Aempty", Path(self.tmp.name))

    def test_task_and_record_integrity(self):
        observer.validate(self.manifest, self.record)
        for override in ({"source": "synthetic"}, {"source": "observed"}, {"method": "B"},
                         {"participant_ref": "unknown"}, {"artifact_ref": "wrong"},
                         {"lock_digest": "wrong"}, {"protocol_id": "other"},
                         {"status": "withdrawn"}, {"status": "timeout"},
                         {"answer": "name"}, {"answer": None}, {"elapsed_seconds": 120},
                         {"elapsed_seconds": True}, {"elapsed_seconds": float("nan")},
                         {"ended_at": "2026-06-06"}, {"unapproved": True}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                observer.validate(self.manifest, self.record | override)
        session = practice(101, 2, "A")
        session.act("start", {"consent": True})
        session.act("finish", {"answer": "none"})
        with self.assertRaises(ValueError):
            observer.validate(self.manifest, session.record | {"source": "pending_review"})

    def test_manifest_rejects_changed_slots_answers_and_source(self):
        for override in ({"source": "synthetic"}, {"control_instructions": "abbreviated"},
                         {"allocation": {}}, {"answers": {}}, {"bindings": {}}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                observer.validate(self.manifest | override, self.record)
        changed = deepcopy(self.manifest)
        changed["allocation"]["Aempty"] = changed["allocation"]["Bempty"]
        with self.assertRaises(ValueError):
            observer.validate(changed, self.record)
        wrong = deepcopy(self.manifest)
        wrong["answers"]["multiple"] = ["none"]
        with self.assertRaises(ValueError):
            observer.validate(wrong, self.record)

    def test_no_authentication_or_network_during_local_review(self):
        folder = Path(self.tmp.name)
        a, b = folder / "m.json", folder / "r.json"
        a.write_text(json.dumps(self.manifest))
        b.write_text(json.dumps(self.record))
        before = set(folder.iterdir())
        with patch.object(observer, "_request") as request, patch.object(observer, "sign_observation") as sign:
            with patch("sys.argv", ["observer", "--mission", "a"*32, "--record", str(b), "--manifest", str(a)]):
                observer.main()
            flags = {"consent_ref": "fixture", "assisted": False, "violation": False, "approved": True}
            for overrides in ({"port": 0}, {"port": "8000/path"}, {"approved": False},
                              {"consent_ref": ""}, {"assisted": 1}, {"violation": None}):
                with self.assertRaises(ValueError):
                    observer.submit("a"*32, self.manifest, self.record, **(flags | overrides))
            with self.assertRaises(ValueError):
                observer.submit("../../other", self.manifest, self.record, **flags)
            sign.assert_not_called()
            request.assert_not_called()
        self.assertEqual(json.loads(b.read_text()), self.record)
        self.assertEqual(set(folder.iterdir()), before)


class TemporaryService(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.token = secrets.token_hex(32)
        self.secret = secrets.token_hex(32)
        # Avoid clearing the process environment on teardown. Windows drops
        # empty inherited Git config values when they are set a second time.
        env = patch.object(os, "environ", dict(os.environ, BUILDSTENCIL_TOKEN=self.token,
                                             BUILDSTENCIL_OBSERVER_KEY=self.secret))
        env.start()
        self.addCleanup(env.stop)
        path = Path(self.folder.name)
        self.server = BuildStencilServer(("127.0.0.1", 0), JobStore(path / "stub.db"), self.token)
        self.addCleanup(self.server.server_close)
        worker = Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.server.shutdown)
        store = self.server.missions
        self.mid = store.create({"request_id": "create", "problem": "Disposable test fixture"})["id"]
        for method, version in (("A", "V1"), ("B", "B1")):
            mock = method.encode()
            self.server.coordinator.releases.save(
                self.mid, version, (mock, {"digest": sha(mock)}), revision=1)
        # Force multiple pages before the experiment registration.
        for index in range(20):
            store.record(self.mid, "feedback", {"request_id": str(index), "expected_revision": index + 1,
                                               "source": "fixture", "text": "Test fixture"})
        sample = tasks()
        self.exp = "local-test"
        policy = {"source": "observed", "protocol_id": self.exp, "control": "manual",
                  "methods": {"manual": "manual-v1", "A": "V1", "B": "B1"},
                  "required_successes": 4, "seconds_per_success": 60,
                  "minimum_gain": 1, "answers": sample["answers"]}
        ledger = self.server.trials
        ledger.freeze(self.mid, {"request_id": "freeze", "expected_revision": 21, "policy": policy,
                                 "control_instructions": INSTRUCTIONS,
                                 "tasks_digest": observer.tasks_digest(sample)})
        lock = ledger.lock(self.mid, self.exp, {"request_id": "lock", "expected_revision": 22,
                                                "participants": [f"stub-{i}" for i in range(15)]})
        self.manifest = dict(sample, protocol_id=self.exp, **lock)
        self.record = pending(self.manifest, "stub-0", path)

    def submit(self, manifest=None, record=None, **flags):
        data = {"approved": True, "consent_ref": "fixture-only", "assisted": False,
                "violation": False, "port": self.server.server_port}
        return observer.submit(self.mid, manifest or self.manifest, record or self.record, **(data | flags))

    def test_signed_trial_idempotency_and_no_exposed_credentials(self):
        original = deepcopy(self.record)
        receipt = self.submit()
        self.assertEqual(receipt, {"revision": 24, "decision": "unknown", "suspended": False})
        self.assertEqual(receipt, self.submit())
        self.assertEqual(original, self.record)
        entry = self.server.missions.timeline(self.mid, after=23)["events"]
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry[0]["input"]["trial"]["source"], "observed")
        self.assertNotIn(self.secret, json.dumps([entry, receipt]))
        self.assertNotIn(self.token, json.dumps([entry, receipt]))
        with self.assertRaisesRegex(ValueError, "409"):
            self.submit(assisted=True)

    def test_registration_and_slot_preflight(self):
        def api(path, body=None):
            return observer._request(self.server.server_port, self.token,
                                     "/missions/"+self.mid+path, body)

        roster = [f"slot-{i}" for i in range(15)]
        with self.assertRaises(ValueError):
            register(api, tasks(), roster[:-1], "fresh", 23)
        self.assertEqual(api("")["revision"], 23)
        manifest = register(api, tasks(), roster, "fresh", 23)
        self.assertEqual(register(api, tasks(), roster, "fresh", 23), manifest)
        for person in roster:
            self.assertEqual(check_slot(api, self.mid, manifest, person),
                             manifest["allocation"][person]["method"])
        one = pending(manifest, roster[0], Path(self.folder.name))
        self.submit(manifest, one)
        with self.assertRaisesRegex(ValueError, "already"):
            check_slot(api, self.mid, manifest, roster[0])
        second = pending(manifest, roster[1], Path(self.folder.name))
        self.submit(manifest, second, violation=True)
        with self.assertRaisesRegex(ValueError, "eligible"):
            check_slot(api, self.mid, manifest, roster[2])

    def test_reject_different_task_rows_even_when_answer_is_unchanged(self):
        swapped = deepcopy(self.manifest)
        swapped["cases"]["single"].reverse()
        self.assertEqual(key(swapped["cases"]["single"]), swapped["answers"]["single"])
        with self.assertRaisesRegex(ValueError, "Frozen task"):
            self.submit(manifest=swapped)
        with self.assertRaisesRegex(ValueError, "predates"):
            old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
            self.submit(record=self.record | {"ended_at": old})
        self.assertEqual(self.server.missions.get(self.mid)["revision"], 23)

    def test_invalid_signature_and_bearer_token(self):
        for name, code in (("BUILDSTENCIL_OBSERVER_KEY", "400"), ("BUILDSTENCIL_TOKEN", "401")):
            with patch.dict(os.environ, {name: secrets.token_hex(32)}), self.assertRaisesRegex(ValueError, code):
                self.submit()
        self.assertEqual(self.server.missions.get(self.mid)["revision"], 23)

    def test_corrupt_artifact_is_rejected_before_signing(self):
        db = self.server.missions.connect()
        try:
            with db:
                db.execute("UPDATE product_releases SET archive=? WHERE mid=?", (b"changed", self.mid))
        finally:
            db.close()
        with patch.object(observer, "sign_observation") as sign, self.assertRaisesRegex(ValueError, "eligible"):
            self.submit()
        sign.assert_not_called()

    def test_guardrail_stops_exposure(self):
        receipt = self.submit(violation=True)
        self.assertTrue(receipt["suspended"])
        with self.assertRaisesRegex(ValueError, "eligible"):
            other = pending(self.manifest, "stub-1", Path(self.folder.name))
            self.submit(record=other)
        self.assertEqual(self.server.missions.get(self.mid)["revision"], 24)
