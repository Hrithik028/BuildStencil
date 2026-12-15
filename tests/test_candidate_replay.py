"""Candidate verification gates. Set BUILDSTENCIL_LIVE_SMOKE=1 for Docker and Chrome."""
import json
import os
from pathlib import Path

import pytest

from buildstencil.containers import ContainerError, verify_http_project
from buildstencil.mission_store import Conflict, MissionStore
from buildstencil.pilots import contract, source
from buildstencil.projects import checks_passed, load_project
from buildstencil.releases import Releases, combine_checks, replay_release, verify_candidate
from buildstencil.workflow import ReplayError


def approve(files, checks, results, observations):
    assert files and observations and checks_passed(results, checks)
    return {"approved": True, "explanation": "Private review notes should stay out of the download"}


def reject(*args):
    return {"approved": False, "explanation": "Not approved for the pilot"}


def regress(case):
    files = source("V2")
    if case == "duplicate-tie":
        files["logic.py"] = files["logic.py"].replace(
            "best = max(counts.values())",
            "counts = Counter(key for row in rows for key in row)\n        best = max(counts.values())",
        )
    elif case == "empty-row":
        files["logic.py"] = files["logic.py"].replace("1 <= len(row)", "0 <= len(row)")
    assert files != source("V2")
    return files


@pytest.mark.skipif(os.getenv("BUILDSTENCIL_LIVE_SMOKE") != "1", reason="opt-in Docker and Chrome")
def test_actual_failure_probes():
    target = Path("artifacts/qa")
    target.mkdir(parents=True, exist_ok=True)
    evidence = {"source": "Docker and Chrome failure probes", "rejected": []}
    original = source("V1")
    plan = contract("V1")
    broken = original | {"index.html": original["index.html"].replace(
        "event.preventDefault();", 'event.preventDefault();out.textContent="Submit stalled";out.hidden=false;return;'
    )}
    assert broken != original
    results = verify_http_project(broken, plan["checks"])
    assert checks_passed(results, plan["checks"])
    evidence["broken_submit_http"] = results
    screenshot = target / "failed-submit.png"
    with pytest.raises(ContainerError, match="Browser assertion failed"):
        verify_candidate(broken, plan, approve, screenshot=screenshot)
    assert screenshot.read_bytes().startswith(b"\x89PNG")
    evidence["rejected"].append("browser_stalled_despite_passing_http")
    with pytest.raises(ReplayError, match="review rejected"):
        verify_candidate(original, plan, reject)
    evidence["rejected"].append("reviewer_veto")
    for case in ("duplicate-tie", "empty-row"):
        with pytest.raises(ReplayError, match=case):
            verify_candidate(regress(case), contract("V2"), approve)
        evidence["rejected"].append(case)
    (target / "failure-probes.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")


def probe(files, checks, journey, *, screenshot=None):
    results = [{"id": "startup", "status": 200, "passed": True}]
    results.extend({"id": c["id"], "status": c["status"], "passed": True} for c in checks)
    observed = [" ".join(s[2:]) for s in journey if s[0] == "expect"]
    return results, observed


def test_restart_replays_two_candidates_and_frozen_parent(tmp_path):
    db = tmp_path / "missions.db"
    store = MissionStore(db)
    mid = store.create({"problem": "Pick a shared slot", "request_id": "create"})["id"]
    releases = Releases(store)
    originals = {}
    for version in ("V1", "B1"):
        originals[version] = verify_candidate(source(version), contract(version), approve, probe=probe)
        releases.save(mid, version, originals[version], revision=1)

    reopened = MissionStore(db)
    releases = Releases(reopened)
    parent = releases.get(mid, "V1")
    updated = contract("V2")
    updated["checks"] = updated["checks"][4:]  # The engine must inherit all prior checks.
    repaired = verify_candidate(source("V2"), updated, approve, parent=parent, probe=probe)
    assert repaired[1]["parent_digest"] == parent[1]["digest"]
    assert repaired[1]["journey"][:len(parent[1]["journey"])] == parent[1]["journey"]
    releases.save(mid, "V2", repaired, revision=1)
    with pytest.raises(Conflict, match="already exists"):
        releases.save(mid, "V1", repaired, revision=1)
    for version, count in (("V1", 4), ("B1", 3), ("V2", 6)):
        archive, evidence = releases.get(mid, version)
        if version in originals:
            assert archive == originals[version][0]
        assert evidence["check_count"] == count
        files, report = load_project(archive)
        assert files == source(version)
        assert "Private review notes" not in json.dumps(report)
        assert report["plan"]["checks"] == contract(version)["checks"]
        results = replay_release(archive, evidence, probe=probe)
        assert len(results) == count + 1
    assert reopened.get(mid)["recommendation"] is None


def test_tampered_archive_and_browser_results_stop_replay():
    package = verify_candidate(source("V1"), contract("V1"), approve, probe=probe)
    data, evidence = package
    with pytest.raises(ReplayError, match="digest"):
        replay_release(data + b"changed", evidence, probe=probe)
    with pytest.raises(ReplayError, match="Browser evidence"):
        replay_release(data, evidence | {"observations": ["wrong result"]}, probe=probe)
    with pytest.raises(ReplayError, match="digest"):
        verify_candidate(source("V2"), contract("V2"), approve, parent=(data + b"changed", evidence), probe=probe)
    with pytest.raises(ReplayError, match="review rejected"):
        verify_candidate(source("V1"), contract("V1"), reject, probe=probe)


def test_check_id_cannot_change_meaning():
    parent = contract("V1")["checks"]
    with pytest.raises(ValueError, match="meaning"):
        combine_checks(parent, [parent[0] | {"path": "/different"}])


@pytest.mark.parametrize("case", ["duplicate-tie", "empty-row", "browser", "missing-result"])
def test_bad_second_iteration_is_rejected_before_review(case):
    parent = verify_candidate(source("V1"), contract("V1"), approve, probe=probe)

    def faulty(files, checks, journey, *, screenshot=None):
        results, observed = probe(files, checks, journey)
        if files == source("V2"):
            if case == "browser":
                observed = []
            elif case == "missing-result":
                results.pop()
            else:
                next(r for r in results if r["id"] == case)["passed"] = False
        return results, observed

    def unexpected_review(*args):
        pytest.fail("A broken build reached independent review")

    with pytest.raises(ReplayError, match="Verification failed"):
        verify_candidate(source("V2"), contract("V2"), unexpected_review, parent=parent, probe=faulty)
    assert replay_release(*parent, probe=probe)


def test_coordinator_rejects_stale_versions(tmp_path):
    store = MissionStore(tmp_path / "state.db")
    mission = store.create({"problem": "Compare study times", "request_id": "create"})
    releases = Releases(store)
    package = verify_candidate(source("V1"), contract("V1"), approve, probe=probe)
    with pytest.raises(Conflict, match="Stale release"):
        releases.save(mission["id"], "draft", package, revision=0)
    with pytest.raises(LookupError):
        releases.get(mission["id"], "draft")
