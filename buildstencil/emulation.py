"""Run local milestone emulations and label every result as non-release evidence."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor

from buildstencil import cohort, device_acceptance
from buildstencil.endurance import audit, sample, STEP, SLOTS
from buildstencil.missions import intake
from buildstencil.mission_store import MissionStore
from buildstencil.planning import _prototypes
from buildstencil.preflight import inspect as preflight
from buildstencil.readiness import evaluate
from buildstencil.research import digest, investigate
from buildstencil.scheduler import Scheduler
from buildstencil.staging import rehearse
from buildstencil.trials import TrialStore, sign_observation
from buildstencil.worktrees import Workspace
from fieldkit.batch import ingest


def _cohort(revision):
    kinds = cohort.KINDS
    cases, expected = [], {}
    for kind in kinds:
        for i in range(3):
            brief = dict(problem=f"Emulated {kind} task {i}", profile="adaptive")
            holdout = [dict(input=n, expected=dict(result=n + i)) for n in (1, 4)]
            cases.append(dict(kind=kind, brief=brief, holdout=holdout))
            expected[cohort.digest(brief)] = [row["expected"] for row in holdout]
    plan = cohort.freeze(cases, revision)
    lock = cohort.digest(plan)
    receipts = []
    for n, token in enumerate(plan["key"]):
        case = plan["key"][token]
        receipts.append(dict(token=token, run=f"synthetic-run-{n}", revision=revision, lock=lock,
                             artifact=hashlib.sha256(token.encode()).hexdigest(), calls=8, repairs=0,
                             interventions=0, violations=0, elapsed_ms=10, status="finished",
                             replay=True, observations=expected[case["problem"]]))
    scored = cohort.score(plan, receipts, lock, revision)
    return dict(source="synthetic", pairs=12, allocations=24, score=scored["technical"],
                history_default=scored["history_default"],
                participant_benefit=scored["participant_benefit"], counts_for_release=False)


def _device(root):
    source = root / "source.zip"
    apk = root / "preview.apk"
    source.write_bytes(b"synthetic source")
    apk.write_bytes(b"synthetic apk")
    package = "org.buildstencil.preview.p" + hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    values = {"settings": "1", "ro.build.version.sdk": "35", "ro.product.model": "Synthetic emulator",
              "ro.kernel.qemu": "1"}

    def runner(args, **kwargs):
        command = args[4]
        query = args[5] if command == "getprop" else command
        if command == "pm":
            value = "package:/data/app/~~test/base.apk"
        elif command == "sha256sum":
            value = hashlib.sha256(apk.read_bytes()).hexdigest() + "  /data/app/~~test/base.apk"
        elif command == "settings":
            value = values["settings"]
        elif command == "getprop" and query in values:
            value = values[query]
        else:
            raise ValueError("Unexpected simulated device command")
        return SimpleNamespace(stdout=value)

    result = device_acceptance.observe("synthetic-device", source, apk, lambda _: "pass", runner=runner)
    return dict(source="simulated_adb", journeys=len(result["observations"]),
                all_passed=set(result["observations"].values()) == {"pass"},
                distribution=result["distribution"], counts_for_release=False)


def _field_batch(folder):
    now = 1700000000
    mission_store = MissionStore(folder / "field.db", clock=lambda: now)
    mid = mission_store.create(dict(request_id="emulation-start", problem="Emulate a study"))["id"]
    versions = {"v1": hashlib.sha256(b"release-one").hexdigest(),
                "v2": hashlib.sha256(b"release-two").hexdigest()}
    observer_key = "synthetic-emulation-only-observer-key"
    store = TrialStore(mission_store, lambda db, mission, version: versions.get(version),
                       {"local": observer_key})
    exp = "emulated-withdrawal"
    policy = dict(protocol_id=exp, source="observed",
                  methods={"manual": "manual", "A": "v1", "B": "v2"}, control="manual",
                  answers={f"case{i}": ["yes"] for i in range(5)},
                  required_successes=4, minimum_gain=1, seconds_per_success=60)
    store.freeze(mid, dict(request_id="freeze", expected_revision=mission_store.get(mid)["revision"],
                           policy=policy, control_instructions="Synthetic emulation only"))
    locked = store.lock(mid, exp, dict(
        request_id="lock", expected_revision=mission_store.get(mid)["revision"],
        participants=[f"synthetic-person-{n}" for n in range(15)]))
    entries, consent = [], {}
    for participant, assignment in locked["allocation"].items():
        method, case = assignment["method"], assignment["case_id"]
        body = dict(request_id="trial-" + participant, expected_revision=mission_store.get(mid)["revision"],
                    trial=dict(trial_id="session-" + participant, protocol_id=exp, method=method,
                              participant_ref=participant, case_id=case, source="observed",
                              artifact_ref=locked["bindings"][method], elapsed_seconds=20, answer="yes",
                              assisted=False, status="answered", violation=False,
                              observed_at=datetime.fromtimestamp(now, timezone.utc).isoformat()),
                    observer="local", consent_ref="consent-" + participant)
        receipt = body["consent_ref"]
        consent[receipt] = [mid, exp, locked["lock_digest"], participant, "evaluate"]
        body.pop("request_id")
        body.pop("expected_revision")
        body["signature"] = sign_observation(observer_key, mid, locked["lock_digest"], body)
        entries.append(body)
    initial = ingest(store, mid, exp, entries, consent)
    replay = ingest(store, mid, exp, entries, consent)
    removed = entries[0]
    consent[removed["consent_ref"]][-1] = "withdraw"
    correction = dict(removed, supersedes=removed["trial"]["trial_id"], reason="withdrawal",
                      trial=dict(removed["trial"], trial_id="withdrawal", status="withdrawn",
                                 elapsed_seconds=None, answer=None))
    correction["signature"] = sign_observation(observer_key, mid, locked["lock_digest"], correction)
    withdrawn = ingest(store, mid, exp, [correction], consent)
    return dict(source="synthetic_fixture", initial_observations=initial["active"],
                idempotent_replay=replay["accepted"] == 0, withdrawal_retracted=withdrawn["active"] == 14,
                missing_after_withdrawal=withdrawn["missing"], counts_for_release=False)


def _readiness_hold(root, revision):
    root.mkdir()
    future = "2099-01-01T00:00:00+00:00"
    past = "2026-12-01T00:00:00+00:00"
    refs = {}
    for gate in ("technical", "continuity", "participant_outcome"):
        proof = dict(gate=gate, revision=revision, result="passed", evidence_class="simulated",
                     blockers=[], interventions=0, tested_at=past, expires_at=future)
        if gate == "continuity":
            proof.update(source="simulated_clock", checkpoints=29, calls=0, max_gap_seconds=21600)
        if gate == "participant_outcome":
            proof.update(source="synthetic", participants=15)
        path = root / (gate + ".json")
        raw = json.dumps(proof, separators=(",", ":")).encode()
        path.write_bytes(raw)
        refs[gate] = dict(path=path.name, sha256=hashlib.sha256(raw).hexdigest())
    proof = dict(capability="bounded-local-build", revision=revision, result="passed",
                 evidence_class="simulated", blockers=[], interventions=0, tested_at=past, expires_at=future)
    raw = json.dumps(proof, separators=(",", ":")).encode()
    (root / "capability.json").write_bytes(raw)
    manifest = dict(revision=revision, capabilities=[dict(
        id="bounded-local-build", label="Bounded local build",
        evidence=[dict(path="capability.json", sha256=hashlib.sha256(raw).hexdigest())])], gates=refs)
    result = evaluate(manifest, root)
    return dict(source="synthetic", verdict=result["verdict"], issues=result["issues"],
                reason="Emulated receipts must not clear real release gates", counts_for_release=False)


def _recovery(folder):
    clock = [1700000000]
    store = MissionStore(folder / "recovery.sqlite", clock=lambda: clock[0])
    mid = store.create(dict(request_id="recovery-create", profile="adaptive", deliverable="process",
                            auto_recover=True, problem="Emulate recovery after a worker result"))["id"]
    runner = Scheduler(store, lease_seconds=30)
    runner.action(mid, dict(request_id="schedule", expected_revision=1, action="schedule"))
    lease = runner.claim()
    runner.stage(lease, "dispatched")
    runner.stage(lease, "reviewed", dict(progress=True, next_action="Resume from saved result"))
    clock[0] += 31
    restarted = Scheduler(MissionStore(store.path, clock=lambda: clock[0]))
    replay = restarted.claim()
    report = dict(source="simulated_crash", iteration=restarted.store.get(mid)["iterations"],
                  no_second_dispatch=replay is None, counts_for_release=False)
    runner.close()
    restarted.close()
    return report


def _preflight():
    brief = intake(dict(profile="studio", kind="api", problem="Build a calculator API",
                        budget={"max_agent_calls": 8, "max_iterations": 3}))
    with TemporaryDirectory(prefix="stencil-preflight-") as folder:
        result = preflight(brief, Path(folder), remaining=1, disk=0, seconds=0, offline=True)
    return dict(source="synthetic", ready=result["ready"], blocked=result["blocked"],
                no_dispatch=result["blocked"] != [], counts_for_release=False)


def _research():
    problem = "Library shift handover items go missing"
    first_sources = [dict(id="shift", text="Staff count the items but the list is split across rooms.")]
    first = investigate(problem, first_sources, now=1700000000)
    changed = investigate(problem, [dict(id="shift", text="Staff count the items and align one shared list.")],
                          now=1700003600, previous=first)
    return dict(source="synthetic", alternatives=len(first["hypotheses"]),
                control_present=any(row["arm"] == "manual" for row in first["hypotheses"]),
                change_reopened=bool(changed["changed"]), affected=len(changed["affected"]),
                counts_for_release=False)


def _worktrees(folder):
    ws = Workspace(folder, {"app.py": "print('seed')\n"})
    left, right = ws.checkout("candidate-a", ws.base), ws.checkout("candidate-b", ws.base)
    a = ws.commit(left, {"a.txt": "candidate A\n"}, ["a.txt"])
    b = ws.commit(right, {"b.txt": "candidate B\n"}, ["b.txt"])
    isolated = "a.txt" not in right.files and "b.txt" not in left.files and a != b
    ws.cleanup(left)
    ws.cleanup(right)
    return dict(source="local_git", isolated=isolated, separate_commits=a != b,
                counts_for_release=False)


def _capacity(folder):
    clock = [1700000000]
    db = folder / "capacity.sqlite"
    store = MissionStore(db, clock=lambda: clock[0])
    left, right = Scheduler(store), Scheduler(MissionStore(db, clock=lambda: clock[0]))
    mids = []
    for n in range(8):
        mid = store.create(dict(request_id=f"mission-{n}", profile="adaptive", deliverable="process",
                                problem=f"Synthetic fairness mission {n}"))["id"]
        left.action(mid, dict(request_id=f"schedule-{n}", expected_revision=1, action="schedule"))
        mids.append(mid)
    served = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(4):
            pair = list(pool.map(lambda runner: runner.claim(), [left, right]))
            if any(lease is None for lease in pair):
                raise RuntimeError("Global capacity unexpectedly starved a mission")
            served.extend(lease.mid for lease in pair)
            for lease in pair:
                lease.scheduler.finish(lease, dict(progress=True, next_action="next synthetic round"))
            clock[0] += 24 * 3600
    left.close()
    right.close()
    return dict(source="synthetic", capacity=left.capacity(), missions=8, rounds=4,
                all_served=len(set(served)) == 8, counts_for_release=False)


def run(revision):
    if not isinstance(revision, str) or len(revision) != 40:
        raise ValueError("Supply the current full Git revision")
    results = {}
    with TemporaryDirectory(prefix="buildstencil-emulation-") as scratch:
        root = Path(scratch)
        # Simulate a complete week by advancing a fake wall clock at six-hour intervals.
        endurance_dir = root / "virtual-week"
        start = 1700000000
        for slot in range(SLOTS):
            result = sample(endurance_dir, lambda slot=slot: start + slot * STEP)
        checked = audit(endurance_dir, lambda: start + (SLOTS - 1) * STEP)
        results["M21"] = dict(source="virtual_clock", simulated_hours=STEP * (SLOTS - 1) / 3600,
                              status=checked["status"], checkpoints=checked["checkpoints"],
                              max_gap_seconds=checked["max_gap_seconds"], counts_for_release=False)
        results["M26"] = _recovery(root)
        results["M27"] = _preflight()
        results["M28"] = _research()
        hypotheses = _prototypes("Library shift handover items go missing")
        results["M29"] = dict(source="synthetic", hypotheses=len(hypotheses),
                              distinct_interventions=len({row[1] for row in hypotheses}) == 2,
                              counts_for_release=False)
        results["M30"] = _worktrees(root / "worktrees")
        results["M31"] = _cohort(revision)
        results["M33"] = _device(root)
        source = root / "state.sqlite"
        from contextlib import closing
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("PRAGMA user_version=1")
            db.execute("CREATE TABLE events(event_id TEXT PRIMARY KEY, amount INTEGER NOT NULL)")
            db.executemany("INSERT INTO events VALUES(?,?)", [("seed-1", 1), ("seed-2", 2)])
        writes = [dict(event_id=f"synthetic-write-{n}", amount=n) for n in range(20)]
        staged = rehearse(source, root / "staging-run",
                          dict(from_version=1, columns=[dict(table="events", name="note", type="TEXT")]),
                          writes, fail_after=7)
        results["M34"] = staged
        results["M35"] = _field_batch(root)
        results["M36"] = _capacity(root)
        clock = [1700000000]
        runner = Scheduler(MissionStore(root / "health.db", clock=lambda: clock[0]))
        runner._pulse(2)
        clock[0] += 31
        stale = runner.health()
        restarted = Scheduler(MissionStore(root / "health.db", clock=lambda: clock[0]))
        restarted._pulse(2)
        recovered = restarted.health()
        runner._pulse(0, "stopped")
        restarted._pulse(0, "stopped")
        results["M37"] = dict(source="virtual_clock", stale_detected=stale["stale_instances"] == 1,
                              restart_visible=recovered["running_instances"] == 1,
                              state=recovered["state"], counts_for_release=False)
        results["M38"] = _readiness_hold(root / "readiness", revision)
        result_path = Path(__file__).resolve().parents[1] / "docs" / "runtime-conformance-2026-12-26.json"
        runtime = json.loads(result_path.read_text(encoding="utf-8-sig"))
        results["M32"] = dict(source="real_docker_fixture", runtimes=[row["manifest"]["runtime"] for row in runtime],
                              all_passed=all(row["verdict"] == "fixture_passed" for row in runtime),
                              counts_for_release=False)
    return dict(format=1, revision=revision, evidence_class="synthetic_emulation",
                release_eligible=False, milestones=results,
                open_real_world_gates=["M21", "M31", "M33", "M34", "M35", "M37", "M38"],
                note="All successful scenarios are staged software emulations. They are not participant, physical-device, hosted deployment, or elapsed-time evidence.")


if __name__ == "__main__":
    import argparse
    import subprocess
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    report = run(revision)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))
