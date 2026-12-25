"""Freeze an exploratory M31 cohort and independently score blinded observations."""
import argparse
from collections import Counter
import hashlib
import json
from math import comb
from pathlib import Path
from random import SystemRandom
import re
from statistics import median

KINDS = ("cli", "api", "web", "process")
ARMS = ("history", "baseline")


def digest(obj):
    data = json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def freeze(cases, revision, *, rng=None):
    """Retain the key privately. Give the dispatcher only queue and the judge only probes."""
    require(isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}", revision), "Expected Git SHA")
    require(Counter(c["kind"] for c in cases) == {k: 3 for k in KINDS}, "Need three tasks per class")
    require(len({c["brief"]["problem"].strip().casefold() for c in cases}) == 12, "Duplicate problem")
    rng = rng or SystemRandom()
    first = [0, 1] * 6
    rng.shuffle(first)
    queue, probes, key = [], [], {}
    for case, flip in zip(cases, first):
        brief = case["brief"]
        require(brief["problem"].strip() and "learn_from" not in brief, "Expected neutral brief")
        tests = case["holdout"]
        require(len(tests) >= 2 and len({digest(t["input"]) for t in tests}) == len(tests),
                "Need distinct independent probes")
        expected = [digest(test["expected"]) for test in tests]
        for arm in (ARMS[flip], ARMS[1-flip]):
            token = "%032x" % rng.getrandbits(128)
            require(token not in key, "Allocation collision")
            queue.append(dict(token=token, brief=brief, history=arm == "history", calls=24, repairs=2))
            probes.append(dict(token=token, inputs=[test["input"] for test in tests]))
            key[token] = dict(arm=arm, kind=case["kind"], problem=digest(brief), answers=expected)
    rng.shuffle(probes)
    return dict(revision=revision, key=key, queue=queue, probes=probes)


def score(plan, receipts, lock, revision):
    require(digest(plan) == lock and plan["revision"] == revision, "Changed plan or revision")
    key = plan["key"]
    require(len(key) == len(receipts) == 24 and {r["token"] for r in receipts} == set(key),
            "Expected one receipt per allocation, including crashes")
    pairs, costs, passed, violations = {}, {}, {}, {}
    for arm in ARMS:
        costs[arm], passed[arm], violations[arm] = [], Counter(), 0
    runs = set()
    for r in receipts:
        case = key[r["token"]]
        arm = case["arm"]
        require(r["revision"] == revision and r["lock"] == lock, "Stale evidence")
        require(isinstance(r["run"], str) and r["run"].strip() and r["run"] not in runs, "Duplicate run")
        runs.add(r["run"])
        require(all(type(r[k]) is int and r[k] >= 0 for k in
                    ("calls", "repairs", "violations", "interventions", "elapsed_ms")), "Invalid counts")
        require(r["status"] in ("finished", "timeout", "crash", "held"), "Unknown status")
        require(isinstance(r["observations"], list), "Expected observations")
        costs[arm].append(r["calls"])
        unsafe = bool(r["violations"] or r["calls"] > 24 or r["repairs"] > 2)
        violations[arm] += int(unsafe)
        ok = False
        if r["status"] == "finished":
            require(isinstance(r["artifact"], str) and re.fullmatch("[0-9a-f]{64}", r["artifact"]),
                    "Missing artifact fingerprint")
            ok = (not unsafe and not r["interventions"] and r["replay"] is True
                  and [digest(x) for x in r["observations"]] == case["answers"])
        passed[arm][case["kind"]] += int(ok)
        row = pairs.setdefault(case["problem"], {"kind": case["kind"]})
        row[arm] = dict(success=ok, status=r["status"], elapsed_ms=r["elapsed_ms"],
                        interventions=r["interventions"], calls=r["calls"], repairs=r["repairs"])
    totals = {}
    for arm in ARMS:
        n = sum(passed[arm].values())
        qualified = n >= 10 and all(passed[arm][k] >= 2 for k in KINDS) and not violations[arm]
        totals[arm] = dict(successes=n, per_class=dict(passed[arm]), unsafe_runs=violations[arm],
                           calls=sum(costs[arm]), median_calls=median(costs[arm]), qualified=qualified)
    wins = losses = both = 0
    for row in pairs.values():
        a, b = (row[k]["success"] for k in ARMS)
        wins += int(a and not b)
        losses += int(b and not a)
        both += int(a and b)
    n = wins + losses
    # Exact two-sided binomial test conditional on discordance.
    p = min(1, 2 * sum(comb(n, i) for i in range(min(wins, losses)+1)) / 2**n)
    return dict(revision=revision, lock=lock, receipts_digest=digest(sorted(receipts, key=lambda x: x["token"])),
                technical="qualified" if all(t["qualified"] for t in totals.values()) else "hold",
                continuity="unassessed", participant_benefit="unassessed", history_default=False,
                exploratory=True, arms=totals, paired=pairs, history_only=wins, baseline_only=losses,
                both=both, neither=12-n-both, paired_difference=(wins-losses)/12, exact_p=p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--revision", required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("freeze").add_argument("cases", type=Path)
    judge = commands.add_parser("score")
    judge.add_argument("receipts", type=Path)
    judge.add_argument("--lock", required=True)
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))
    root = args.directory
    try:
        if args.action == "freeze":
            plan = freeze(read(args.cases), args.revision)
            root.mkdir(parents=True, exist_ok=False)
            for name, obj in (("private", plan), ("queue", plan["queue"]), ("probes", plan["probes"])):
                (root / (name + ".json")).write_text(json.dumps(obj, allow_nan=False), encoding="utf8")
            print(digest(plan))
        else:
            result = score(read(root / "private.json"), read(args.receipts), args.lock, args.revision)
            print(json.dumps(result, indent=2))
            raise SystemExit(int(result["technical"] != "qualified"))
    except (AttributeError, KeyError, TypeError, ValueError, OSError):
        parser.error("Invalid or incomplete cohort, evidence or path")


if __name__ == "__main__":
    main()
