"""Seeded offline regression cases for four independent text tasks."""
import argparse
import json
from pathlib import Path
from random import Random

from buildstencil.containers import verify_http_project
from buildstencil.projects import load_project, validate_checks
from buildstencil.releases import replay_release, sha


def clock(t):
    return f"{t//60:02}:{t%60:02}"


def cases(seed):
    rng = Random(seed)
    data = {k: [] for k in ("duration", "parcel", "room", "lift")}
    for i in range(32):
        amounts = [rng.randrange(86400) for _ in range(i+1)]
        total = sum(amounts)
        data["duration"].append(("\n\n".join(f"{x//60}:{x%60:02}" for x in amounts),
                                 f"{total//3600}:{clock(total%3600)}\n"))
        ids = rng.sample(range(1, 121), i+3)
        ids += ids[:2]
        rng.shuffle(ids)
        order = sorted(set(ids))
        runs = [str(a+1) if b == a+2 else f"{a+1}-{b-1}"
                for a, b in zip(order, order[1:]) if b > a+1]
        data["parcel"].append(("\t".join(map(str, ids)), ",".join(runs)))
        intervals = []
        for _ in range(i+1):
            a = rng.randrange(1440)
            intervals.append((a, rng.randint(a+1, min(a+90, 1440))))
        minutes, end = 0, 0
        for a, b in sorted(intervals):
            minutes += max(0, b-max(end, a))
            end = max(end, b)
        data["room"].append(("\n".join(f" {clock(a)}-{clock(b)} " for a, b in intervals), str(minutes)))
        capacity = rng.randint(2, 100)
        weights = [rng.randint(1, capacity) for _ in range(i+1)]
        # Independent dynamic program over all feasible final trip boundaries.
        dp = [0]
        for n in range(1, len(weights)+1):
            dp.append(1 + min(dp[j] for j in range(n) if sum(weights[j:n]) <= capacity))
        data["lift"].append((" ".join(map(str, [capacity]+weights)), str(dp[-1])+"\n"))
    return data


def run(seed):
    paths = {"duration":["adaptive/136f88168051/A-2.zip"],
             "lift":["lift-run/d5182892ab5ea08368e9b99a99b6ddd029b03fb7a1155ab60d4d356faaf12bd1/release.zip"],
             "parcel":["range-pair/"+a+"/release.zip" for a in ("aided","unaided")],
             "room":["room-pair/"+a+"/release.zip" for a in ("aided","unaided")]}
    rows = []
    for task, tests in cases(seed).items():
        for name in paths[task]:
            path = Path("artifacts") / name
            archive = path.read_bytes()
            replay_release(archive, json.loads(path.with_suffix(".json").read_text()))
            files = load_project(archive)[0]
            failed = []
            for start in range(0, len(tests), 8):
                checks = validate_checks([dict(id=f"case-{i}", path="/run", method="POST", status=200,
                    body_json=json.dumps({"input":text}), json_equals=json.dumps({"output":expected}),
                    body_contains=[], json_nonempty=[]) for i,(text,expected) in enumerate(tests[start:start+8], start)])
                result = verify_http_project(files, checks)
                if [r["id"] for r in result] != ["startup"] + [c["id"] for c in checks] or not result[0]["passed"]:
                    raise RuntimeError("Incomplete batch")
                failed.extend(r["id"] for r in result if not r["passed"])
            rows.append(dict(task=task, release=name, digest=sha(archive), total=len(tests), failed=failed))
            print(name, len(failed), "failures", flush=True)
    return dict(source="synthetic", seed=seed, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=18122026)
    args = parser.parse_args()
    report = run(args.seed)
    args.output.write_text(json.dumps(report, indent=2))
    raise SystemExit(int(any(row["failed"] for row in report["rows"])))
