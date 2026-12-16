"""Replay release evidence and score unseen technical cases against packaged projects."""
import argparse
import json
from pathlib import Path

from buildstencil.containers import ContainerError, verify_http_project
from buildstencil.projects import checks_passed, load_project, validate_checks
from buildstencil.releases import replay_release, sha
from buildstencil.workflow import ReplayError


def run_one(path, checks):
    row = dict(release=path.name, replay=False, passed=False)
    try:
        archive = path.read_bytes()
        row["digest"] = sha(archive)
        evidence = json.loads(path.with_suffix(".json").read_text(encoding="utf8"))
        replay_release(archive, evidence)
        row["replay"] = True
        files, _ = load_project(archive)
        results = verify_http_project(files, checks)
        row["passed"] = checks_passed(results, checks)
        row["results"] = results
    except (ReplayError, ContainerError, OSError, KeyError, TypeError, ValueError) as exc:
        row["error"] = type(exc).__name__
    return row


def evaluate(root, suite):
    problems = {}
    paired = dict(aided_only=0, unaided_only=0, both=0, neither=0)
    for name, case in suite.items():
        checks = validate_checks(case["checks"])
        variants = case["releases"]
        if not variants or len(set(variants.values())) != len(variants):
            raise ValueError("Provide distinct release paths for each problem")
        pair = set(variants) == {"aided", "unaided"}
        if not pair and {"aided", "unaided"}.intersection(variants):
            raise ValueError("A history comparison requires exactly two labeled arms")
        paths = {arm: (root / value).resolve() for arm, value in variants.items()}
        if any(not path.is_relative_to(root.resolve()) or path.suffix != ".zip" for path in paths.values()):
            raise ValueError("Use release ZIPs under the selected root")
        if len(set(paths.values())) != len(paths):
            raise ValueError("Duplicate release")
        rows = {arm: run_one(path, checks) for arm, path in paths.items()}
        if pair:
            a, b = rows["aided"], rows["unaided"]
            if a.get("error") or b.get("error"):
                raise ValueError("Cannot score an incomplete pair")
            key = ("both" if b["passed"] else "aided_only") if a["passed"] else (
                "unaided_only" if b["passed"] else "neither")
            paired[key] += 1
        problems[name] = dict(releases=rows, solved=any(r["passed"] for r in rows.values()),
                              contract=sha(json.dumps(checks, sort_keys=True).encode()))
    if not problems:
        raise ValueError("No benchmark problems")
    rows = [r for p in problems.values() for r in p["releases"].values()]
    return dict(source="synthetic", problems=problems, solved=sum(p["solved"] for p in problems.values()),
                passed=sum(r["passed"] for r in rows), total=len(rows), paired=paired)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("--root", type=Path, default=Path("artifacts"))
    args = parser.parse_args()
    report = evaluate(args.root, json.loads(args.suite.read_text(encoding="utf-8-sig")))
    print(json.dumps(report, indent=2))
    raise SystemExit(int(report["passed"] != report["total"]))
