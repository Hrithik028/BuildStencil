"""Compare live discovery decisions with a fixed set of independently written cases."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

from docs.examples.discovery import run

CASES = Path(__file__).with_name("discovery_cases.json")


def evaluate(folder, workers):
    raw = CASES.read_bytes()
    cases = json.loads(raw)
    ids = {c["id"] for c in cases}
    if len(ids) != len(cases) or not all(re.fullmatch("[a-z0-9_-]+", name) for name in ids):
        raise ValueError("Invalid case IDs")
    folder.mkdir(parents=True, exist_ok=False)

    def attempt(row):
        name = row["id"]
        try:
            # Never include the expected route, domain, rationale or rubric in the mission.
            plan = run(row["problem"], folder / name)
            (folder / (name + ".json")).write_text(json.dumps(plan, indent=2), encoding="utf8")
            decision = plan["route"]
        except Exception as error:
            decision = type(error).__name__
        print(name, decision, flush=True)
        return {"id": name, "expected": row["expected"], "actual": decision,
                "matched": decision == row["expected"]}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(attempt, cases))
    summary = {"cases_sha256": sha256(raw).hexdigest(), "cases": len(results),
               "matched": sum(r["matched"] for r in results), "results": results}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True,
                        help="Use one signed-in Codex session per case")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    path = Path("artifacts/discovery") / uuid4().hex
    print(path, flush=True)
    summary = evaluate(path, args.workers)
    print(summary["matched"], "of", summary["cases"], "route matches")
    raise SystemExit(int(summary["matched"] != summary["cases"]))
