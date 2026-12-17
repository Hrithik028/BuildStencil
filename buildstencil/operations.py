"""Evidence-linked release assessment, opt-in technical history and staging exports."""
import argparse
from contextlib import closing
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from buildstencil.mission_report import mission_report
from buildstencil.mission_store import MissionStore
from buildstencil.releases import Releases, replay_release, sha


def assess(report):
    observed = [c for c in report["comparisons"] if c["source"] == "observed"]
    latest = observed[-1] if observed else None
    decision = "await_observations"
    if latest:
        scores = list(latest["scores"].values())
        if any(s["violations"] for s in scores):
            decision = "stop_and_investigate"
        elif scores and not any(s["missing"] for s in scores):
            decision = {"select": "check_recommendation", "retain": "retain_control",
                        "tie": "collect_fresh_cases"}.get(latest["decision"], "hold")
    versions = []
    for release in report["releases"]:
        ready = (release["status"] == "verified" and release["approved"]
                 and (release["checks"] or 0) >= 2 and
                 (release["kind"] == "api" or release["browser_observations"] > 0))
        recommendation = bool(ready and decision == "check_recommendation"
                              and release["version"] == report["recommendation"]
                              and latest["winner"] and latest["lock_digest"]
                              and latest["version_digests"].get(latest["winner"]) == release["digest"])
        versions.append(dict(version=release["version"], digest=release["digest"],
                             technical=bool(ready), recommended=recommendation))
    if decision == "check_recommendation":
        decision = "recommended" if any(v["recommended"] for v in versions) else "hold"
    return dict(decision=decision, versions=versions, observed=latest,
                synthetic_excluded=len(report["comparisons"]) - len(observed))


def repair_lessons(store, ids, runtime):
    """Summarize same-runtime failure categories that preceded verified repairs."""
    hints = {
        "startup": "Check startup, binding and imports before integration.",
        "browser": "Assign explicit ownership for browser interactions and visible feedback.",
        "contract": "Check edge inputs and state transitions against the public interface.",
        "review_rejected": "Review requirements and concurrency before submitting edits.",
        "runtime": "Check runtime compatibility and entry point ownership.",
    }
    totals = {}
    with closing(store.connect()) as db:
        for mid in dict.fromkeys(ids):
            verified = {r["version"]: r["digest"] for r in mission_report(store, mid)["releases"]
                        if r["runtime"] == runtime and r["status"] == "verified" and r["approved"]}
            rows = db.execute("""SELECT response FROM mission_events WHERE mission_id=?
                                 AND operation='checkpoint' ORDER BY revision DESC LIMIT 32""", (mid,))
            for row in rows:
                builds = json.loads(row[0]).get("details", {}).get("builds", {})
                for version, build in builds.items():
                    if (version not in verified or build.get("status") != "verified"
                            or build.get("digest") != verified[version]):
                        continue
                    del verified[version]
                    prior = build.get("previous_attempt")
                    while prior:
                        key = prior.get("diagnosis")
                        # Pre-diagnosis reports stored the review gate as a fixed error.
                        if key is None and prior.get("error") == "ReplayError: Independent review rejected candidate":
                            key = "review_rejected"
                        if key in hints:
                            totals[key] = totals.get(key, 0) + 1
                        prior = prior.get("previous_attempt")
    return [dict(category=k, count=totals[k], guidance=hints[k])
            for k in sorted(totals, key=lambda k: (-totals[k], k))]


def experience(store, ids):
    """Only return aggregate counters, never source descriptions, model prose or identifiers."""
    totals = {}
    for mid in ids:
        report = mission_report(store, mid)
        assessment = assess(report)
        for row, status in zip(report["releases"], assessment["versions"]):
            if not status["technical"] or not row["runtime"]:
                continue
            key = row["kind"] + "/" + row["runtime"]
            counts = totals.setdefault(key, {"verified": 0, "recommended": 0})
            counts["verified"] += 1
            counts["recommended"] += int(status["recommended"])
    return totals


def challenge(store, mid, checks):
    """Run the same fresh sequence in separate containers without changing recommendations."""
    from buildstencil.projects import load_project, validate_checks
    from buildstencil.containers import verify_http_project
    checks = validate_checks(checks)
    digest = sha(json.dumps(checks, sort_keys=True).encode())
    rows = []
    releases = Releases(store)
    for entry in assess(mission_report(store, mid))["versions"]:
        if not entry["technical"]:
            continue
        archive, _ = releases.get(mid, entry["version"])
        if sha(archive) != entry["digest"]:
            raise ValueError("Release changed")
        results = verify_http_project(load_project(archive)[0], checks)
        passed = [r["id"] for r in results if r["passed"]]
        rows.append(dict(version=entry["version"], digest=entry["digest"],
                         passed=passed == ["startup"] + [c["id"] for c in checks],
                         results=results))
    if not rows:
        raise ValueError("No eligible project releases")
    return dict(source="synthetic", checks_digest=digest, versions=rows)


def stage(store, mid, version, output, mode="recommended"):
    """Prepare a verified deployment directory in one archive. Never contact a host."""
    def eligible():
        assessment = assess(mission_report(store, mid))
        entry = next((r for r in assessment["versions"] if r["version"] == version), None)
        if (mode not in ("preview", "recommended") or not entry or not entry["technical"]
                or assessment["decision"] == "stop_and_investigate"
                or (mode == "recommended" and not entry["recommended"])):
            raise ValueError("Release is not eligible for this staging mode")
        return entry["digest"]

    expected = eligible()
    archive, proof = Releases(store).get(mid, version)
    if expected != sha(archive):
        raise ValueError("Release changed")
    replay_release(archive, proof)
    from buildstencil.projects import load_project
    from buildstencil.runtimes import runtime_dockerfile, detect_runtime
    files, _ = load_project(archive)
    runtime = detect_runtime(files)
    if runtime == "node":
        health = ["CMD", "node", "-e",
                  "fetch('http://127.0.0.1:8000/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
    else:
        health = ["CMD", "python", "-I", "-c",
                  "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=2)"]
    service = dict(build={"context": ".", "network": "none"}, image="stencil:" + expected[:16],
                   read_only=True, cap_drop=["ALL"], security_opt=["no-new-privileges:true"],
                   network_mode="none", mem_limit="128m", pids_limit=32,
                   cpus=1, restart="on-failure:3",
                   healthcheck=dict(test=health, interval="15s", timeout="5s", retries=3))
    compose = dict(services={"app": service})
    if runtime == "sqlite":
        volume = "data_" + expected[:16]
        compose["volumes"] = {volume: {}}
        service["volumes"] = [volume + ":/data"]
    contents = {"project/" + name: text for name, text in files.items()}
    contents.update({"Dockerfile": runtime_dockerfile(runtime), "compose.yaml": json.dumps(compose, indent=2),
                     "release.json": json.dumps(dict(mode=mode, digest=expected, runtime=runtime))})
    if eligible() != expected:
        raise ValueError("Release eligibility changed during replay")
    with ZipFile(output, "x", ZIP_DEFLATED) as z:
        for name, text in contents.items():
            z.writestr(name, text)
        z.writestr("SHA256SUMS.txt", "".join(sha(text.encode()) + "  " + name + "\n"
                                            for name, text in sorted(contents.items())))
    return dict(release=expected, bundle=sha(output.read_bytes()), mode=mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--mission", required=True)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--stage", type=Path)
    action.add_argument("--challenge", type=Path)
    parser.add_argument("--version")
    parser.add_argument("--mode", choices=["preview", "recommended"], default="recommended")
    args = parser.parse_args()
    if not args.db.is_file() or bool(args.stage) != bool(args.version):
        parser.error("Use an existing database and supply both --stage and --version for export")
    store = MissionStore(args.db)
    if args.challenge:
        result = challenge(store, args.mission, json.loads(args.challenge.read_text(encoding="utf-8-sig")))
    elif args.stage:
        result = stage(store, args.mission, args.version, args.stage, args.mode)
    else:
        result = assess(mission_report(store, args.mission))
    print(json.dumps(result, indent=2))
