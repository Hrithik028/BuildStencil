"""Independent numeric reference for the synthetic print-shop challenge."""
import json
from pathlib import Path
from random import Random

from buildstencil.releases import replay_release, sha
from buildstencil.containers import verify_http_project
from buildstencil.projects import checks_passed, validate_checks, load_project
from buildstencil.research import digest


def expected(text):
    tokens = text.split()
    if not tokens or any(not s.isascii() or not s.isdecimal() or not 1 <= int(s) <= 9999 for s in tokens):
        return "INVALID"
    capacity, *items = map(int, tokens)
    if any(x > capacity for x in items):
        return "INVALID"
    # Optimize over contiguous partitions instead of simulating greedy packing.
    rolls = [0]
    for end in range(1, len(items)+1):
        used, best = 0, end
        for start in range(end-1, -1, -1):
            used += items[start]
            if used > capacity:
                break
            best = min(best, rolls[start]+1)
        rolls.append(best)
    return str(rolls[-1]*capacity - sum(items))


def check(folder):
    rng = Random(18122026)
    checks = []
    for i in range(8):
        size = rng.randint(7, 200)
        text = " ".join(map(str, [size]+[rng.randint(1, size) for _ in range(3+i)]))
        checks.append(dict(id=f"roll-{i}", method="POST", path="/run", status=200,
                           body_json=json.dumps({"input":text}), body_contains=[], json_nonempty=[],
                           json_equals=json.dumps({"output":expected(text)})))
    validate_checks(checks)
    status = json.loads((folder / "status.json").read_text())
    results = []
    for row in status["exports"]:
        path = folder / row["archive"]
        archive = path.read_bytes()
        if sha(archive) != row["digest"]:
            raise ValueError("Unexpected release")
        replay_release(archive, json.loads(path.with_suffix(".json").read_text()))
        files, report = load_project(archive)
        extra = report["plan"]["challenge"]
        for case in extra:
            if expected(json.loads(case["body_json"])["input"]) != json.loads(case["json_equals"])["output"]:
                raise ValueError("Generated answer differs from independent oracle")
        outcome = verify_http_project(files, checks)
        results.append(dict(version=row["version"], digest=row["digest"], challenge=digest(extra),
                            validated_answers=len(extra), fresh_cases=len(checks),
                            passed=checks_passed(outcome, checks)))
    if len(results) != 2 or len({r["challenge"] for r in results}) != 1:
        raise ValueError("Expected two comparable releases")
    return results


if __name__ == "__main__":
    rows = check(Path("artifacts/roll-run"))
    print(json.dumps(rows, indent=2))
    raise SystemExit(int(not all(r["passed"] for r in rows)))
