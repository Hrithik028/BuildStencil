"""Independent inventory checks against a fresh copy of a verified release."""
import argparse
import json
from pathlib import Path
from random import Random

from buildstencil.containers import verify_http_project
from buildstencil.projects import load_project
from buildstencil.releases import sha


def challenges(seed):
    rng = Random(seed)
    for i in range(40):
        rows = [{"sku": rng.choice(["aB", "AB", "xYz", "Xyz", "Ship", "boat", "Ab", "BOAT"]),
                 "qty": rng.randrange(100000)} for _ in range(1 + i)]
        totals = {sku: sum(r["qty"] for r in rows if r["sku"].upper() == sku)
                  for sku in {r["sku"].upper() for r in rows}}
        yield {"rows": rows}, {"totals": totals}
    for bad in [{"sku":"a"}, {"qty":10}, None, ["a",3],
                {"sku":" A","qty":0}, {"sku":"AB","qty":"31"}, {"sku":"A","qty":0.2},
                {"sku":"Z","qty":False}, {"sku":"Z_","qty":9}, {"sku":"","qty":7}]:
        yield {"rows":[{"sku":"ok","qty":3},bad]}, None


def run(archive, seed):
    raw = archive.read_bytes()
    assert sha(raw) == json.loads(archive.with_suffix(".json").read_text(encoding="utf8"))["digest"]
    checks = [dict(id=f"probe-{i}", path="/totals", method="POST", body_json=json.dumps(body),
                   status=200 if result else 400, json_equals=json.dumps(result or {}),
                   body_contains=[],json_nonempty=[]) for i,(body,result) in enumerate(challenges(seed))]
    checks.append(dict(id="legacy", path="/version", method="GET", body_json="", status=200,
                       json_equals='{"version":1}', body_contains=[], json_nonempty=[]))
    results = verify_http_project(load_project(raw)[0], checks)
    assert len(results) == len(checks) + 1 and results[0]["passed"]
    failures = [r["id"] for r in results[1:] if not r["passed"]]
    report = dict(source="synthetic", seed=seed, digest=sha(raw), failures=failures,
                  passed=len(checks) - len(failures), total=len(checks))
    print(report)
    archive.with_name(archive.stem + "-challenge.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return not failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--seed", type=int, default=512093)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.archive, args.seed) else 1)
