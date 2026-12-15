"""Exercise the real local HTTP service with test doubles for verified artifacts."""

import json
import time

from buildstencil.mission_store import MissionStore
from buildstencil.releases import Releases, sha
from tests.test_mission_continuity import service


def test_scheduled_research_waits_then_resumes_on_new_feedback(tmp_path):
    path = tmp_path / "research.db"
    with service(path) as request:
        status, mission = request("/missions", {"request_id": "start", "profile": "research",
                                                "problem": "Find a shared rehearsal option"})
        assert status == 201
        url = mission["url"]

        def wait_for_checkpoint(iteration):
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                status, current = request(url)
                assert status == 200
                if current["iterations"] == iteration:
                    assert current["status"] == "waiting_for_input"
                    assert current["schedule"]["calls"] == 0
                    return current
                time.sleep(.05)
            raise AssertionError(request(url + "/timeline"))

        assert request(url + "/actions", {
            "request_id": "dispatch", "expected_revision": 1,
            "action": "schedule", "reason": "Study supplied evidence only",
        })[0] == 200
        state = wait_for_checkpoint(1)
        initial = request(url + "/hypotheses")[1]
        assert request(url + "/feedback", {
            "request_id": "new-observation", "expected_revision": state["revision"],
            "source": "owner", "text": "All singers replied but comparison took twenty minutes.",
        })[0] == 200
        wait_for_checkpoint(2)
        updated = request(url + "/hypotheses")[1]
        assert updated["digest"] != initial["digest"]
        report = request(url + "/report")[1]
        assert report["research"]["digest"] == updated["digest"]
        assert "singers" not in json.dumps(report)


def test_locked_comparison_over_http_and_restart(tmp_path):
    path = tmp_path / "studio.sqlite3"
    with service(path) as request:
        status, mission = request("/missions", {"request_id": "new", "problem": "Find a common rehearsal slot"})
        assert status == 201
        url = mission["url"]
        revision = mission["revision"]
        releases = Releases(MissionStore(path))
        for version in ("V1", "B1"):
            # JSON bytes make the artifact transport inspectable via the common HTTP helper.
            archive = json.dumps({"fixture": version}).encode()
            releases.save(mission["id"], version, (archive, {"digest": sha(archive)}), revision=revision)
            assert request(f"{url}/releases/{version}/artifact") == (200, {"fixture": version})
        assert request(url + "/hypotheses")[0] == 200
        assert request(url + "/report", token="untrusted")[0] == 401
        policy = {
            "protocol_id": "chat-v1", "source": "synthetic", "control": "chat",
            "methods": {"chat": "plain", "A": "V1", "B": "B1"},
            "answers": {"overlap": ["wed"], "disjoint": ["none"]},
            "required_successes": 2, "minimum_gain": 1, "seconds_per_success": 60,
        }
        payload = {"request_id": "experiment", "expected_revision": revision, "policy": policy,
                   "control_instructions": "Scan the messages for one shared option."}
        status, frozen = request(url + "/experiments", payload)
        assert status in (200, 201)
        exp = url + "/experiments/chat-v1"
        assert request(exp + "/results")[0] == 409
        roster = {"request_id": "lock", "expected_revision": frozen["revision"],
                  "participants": [f"test-slot-{i}" for i in range(6)]}
        status, locked = request(exp + "/lock", roster)
        assert status == 200
        assert request(exp + "/lock", roster) == (200, locked)
        revision = locked["revision"]
        for participant, slot in locked["allocation"].items():
            method, case = slot["method"], slot["case_id"]
            passed = method == "A" or (method == "B" and case == "overlap")
            trial = {
                "protocol_id": "chat-v1", "source": "synthetic", "trial_id": participant,
                "participant_ref": participant, "method": method, "case_id": case,
                "elapsed_seconds": 58 if passed else 62, "answer": policy["answers"][case][0],
                "status": "answered", "assisted": False, "violation": False, "observed_at": None,
                "artifact_ref": locked["bindings"][method],
            }
            post = {"request_id": participant, "expected_revision": revision, "trial": trial}
            status, receipt = request(exp + "/trials", post)
            assert status == 200
            revision = receipt["revision"]
            assert receipt["recommendation"] is None
        status, result = request(exp + "/results")
        assert status == 200 and result["winner"] == "A" and result["promotion"] is None
        assert request(url + "/report")[0] == 200
    with service(path) as request:
        assert request(exp + "/results") == (200, result)
        assert request(exp + "/trials", post) == (200, receipt)
        for action in ("pause", "resume", "cancel"):
            payload = {"request_id": action, "expected_revision": revision, "action": action,
                       "reason": "Control integration check"}
            status, response = request(url + "/actions", payload)
            assert status == 200
            revision = response["revision"]
        assert request(url)[1]["status"] == "stopped"
