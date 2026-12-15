"""Offline checks for the overnight probe. No real scheduling or elapsed overnight time."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from fieldkit import overnight


LOCAL = timezone(timedelta(hours=11))
EVENING = datetime(2026, 1, 1, 22, 15, tzinfo=LOCAL)


def sample_manifest(start=EVENING):
    return {"pid": os.getpid() + 1, "process": "simulated-previous-interpreter",
            "prepared_at": start.isoformat(), "deadline": start.timestamp() + 72 * 3600,
            "next_at": start.timestamp() + 3600}


class ClockBoundaries(unittest.TestCase):
    def test_eight_elapsed_hours_across_midnight(self):
        self.assertEqual(overnight.check_elapsed(sample_manifest(), EVENING + timedelta(hours=8)), 28800)

    def test_midnight_alone_does_not_count(self):
        with self.assertRaisesRegex(overnight.ProbeError, "eight"):
            overnight.check_elapsed(sample_manifest(), EVENING + timedelta(hours=7, minutes=59))

    def test_eight_daytime_hours_do_not_count(self):
        morning = EVENING.replace(hour=8)
        with self.assertRaisesRegex(overnight.ProbeError, "midnight"):
            overnight.check_elapsed(sample_manifest(morning), morning + timedelta(hours=9))

    def test_future_clock_zone_does_not_imply_overnight(self):
        morning = EVENING.replace(hour=13)
        local = morning + timedelta(hours=8)
        shifted = local.astimezone(timezone(timedelta(hours=14)))
        self.assertNotEqual(morning.date(), shifted.date())
        with self.assertRaisesRegex(overnight.ProbeError, "midnight"):
            overnight.check_elapsed(sample_manifest(morning), shifted)

    def test_same_process_and_expiry_rejected(self):
        for same in [{"pid": os.getpid()}, {"process": overnight.PROCESS_NONCE}]:
            with self.subTest(same=same), self.assertRaisesRegex(overnight.ProbeError, "new Python"):
                overnight.check_elapsed(sample_manifest() | same, EVENING + timedelta(hours=12))
        with self.assertRaisesRegex(overnight.ProbeError, "expired"):
            overnight.check_elapsed(sample_manifest(), EVENING + timedelta(hours=72))


class RestartProtocol(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / "fixture"
        self.folder.mkdir()
        (self.folder / overnight.DATABASE).touch()
        self.before = {"iterations": 1, "revision": 3, "checkpoint_times": [EVENING.timestamp()],
                       "calls": 0, "deadline": EVENING.timestamp() + 72 * 3600,
                       "next_at": EVENING.timestamp() + 3600}
        self.manifest = {
            **sample_manifest(), **self.before, "format": 1, "first_lease": "old-lease",
            "mission": "fixture", "signature": {"module": "unit-test-only"},
        }
        overnight.write_once(self.folder / "prepared.json", self.manifest)

    def test_cli_refuses_missing_checkout_before_writing_state(self):
        state = self.folder / "new-state"
        result = subprocess.run(
            [sys.executable, "-B", str(Path(overnight.__file__)), "prepare",
             "--project", str(self.folder), "--state", str(state)],
            capture_output=True, text=True, timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing project file", result.stderr)
        self.assertFalse(state.exists())

    def test_no_overwrite_or_accidental_use_of_existing_database(self):
        with self.assertRaises(FileExistsError):
            overnight.prepare(self.folder, {}, Mock(), Mock())
        with self.assertRaises(FileExistsError):
            overnight.write_once(self.folder / "prepared.json", {"format": 2})

    def test_failed_preconditions_leave_state_retriable(self):
        store_type = Mock()
        with self.assertRaisesRegex(overnight.ProbeError, "changed"):
            overnight.verify(self.folder, {"module": "other"}, store_type, Mock())
        with patch.object(overnight, "check_elapsed", side_effect=overnight.ProbeError("too early")):
            with self.assertRaisesRegex(overnight.ProbeError, "too early"):
                overnight.verify(self.folder, self.manifest["signature"], store_type, Mock())
        self.assertFalse((self.folder / "verification-started.json").exists())
        store_type.assert_not_called()

    def test_process_fixture_replays_one_checkpoint_and_rejects_reentry(self):
        # A mocked lease in a disposable directory tests orchestration only.
        # Neither the actual scheduler nor real-time acceptance runs here.
        store_type, scheduler_type = Mock(), Mock()
        scheduler = scheduler_type.return_value
        lease = Mock(mid="fixture", token="new-lease")

        def first_tick(handler):
            scheduler.tick.side_effect = None
            scheduler.tick.return_value = None
            return {"details": handler(lease)}

        scheduler.tick.side_effect = first_tick
        after = self.before | {"next_at": datetime.now(timezone.utc).timestamp() + 3600,
                               "iterations": 2, "revision": 4}
        with patch.object(overnight, "check_elapsed", return_value=36000), \
                patch.object(overnight, "inspect_state", side_effect=[self.before, after]):
            receipt = overnight.verify(self.folder, self.manifest["signature"], store_type, scheduler_type)
        self.assertEqual(receipt["iterations"], 2)
        self.assertEqual(scheduler.tick.call_count, 2)
        self.assertEqual(receipt, json.loads((self.folder / "verified.json").read_text(encoding="utf-8")))
        scheduler.close.assert_called_once()
        with self.assertRaisesRegex(overnight.ProbeError, "already completed"):
            overnight.read_manifest(self.folder)

    def test_unexpected_calls_or_checkpoint_count_fails(self):
        store = Mock()
        store.get.return_value = {"iterations": 1, "revision": 3, "deadline": 0,
                                  "recommendation": None}
        store.timeline.return_value = {"events": [
            {"operation": "create"}, {"operation": "action"},
            {"operation": "checkpoint", "response": {"details": {"probe_phase": "before"}}},
        ]}
        scheduler = Mock()
        scheduler.status.return_value = {"status": "active", "scheduled": True,
                                         "active": False, "calls": 1}
        with self.assertRaisesRegex(overnight.ProbeError, "spend"):
            overnight.inspect_state(store, scheduler, "fixture", ["before"])
        with self.assertRaisesRegex(overnight.ProbeError, "history"):
            overnight.inspect_state(store, scheduler, "fixture", ["before", "after"])

    def test_duplicate_dispatch_detected(self):
        scheduler = Mock()
        scheduler.tick.side_effect = [
            {"details": {"probe_phase": "after"}}, {"details": {"probe_phase": "after"}},
        ]
        with self.assertRaisesRegex(overnight.ProbeError, "Duplicate"):
            overnight.run_checkpoint(scheduler, "fixture", "after")


if __name__ == "__main__":
    unittest.main()
