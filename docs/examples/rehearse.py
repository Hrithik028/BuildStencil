"""Offline contract rehearsal for the synthetic study-group example only."""

import json
from pathlib import Path

from buildstencil.projects import validate_checks


def require(condition, message):
    if not condition:
        raise ValueError(message)


def score(seconds, correct, violations, rule):
    require(len(seconds) <= rule["trials"], "Unexpected extra trial")
    require(all(type(t) in (float, int) and t >= 0 for t in seconds), "Invalid duration")
    hits = sum(ok and t <= rule["seconds_per_success"]
               for t, ok in zip(seconds, correct, strict=True))
    if violations > rule["max_false_unanimity"]:
        return hits, "missed"
    if len(seconds) < rule["trials"]:
        return hits, "unknown"
    return hits, "met" if hits >= rule["required_successes"] else "missed"


def rehearse(comparison, scenario, rule):
    if scenario.get("unverified"):
        return "blocked", {}
    times = comparison["synthetic_scores_in_case_order"] | scenario.get("replace_seconds", {})
    control = comparison["control"]
    scores = {}
    for arm, seconds in times.items():
        # All example answers are unaided and correct except the injected error.
        violations = scenario.get("false_unanimity", {}).get(arm, 0)
        correct = [True] * len(seconds)
        if violations:
            correct[1] = False  # Second case has no common option.
        scores[arm] = score(seconds, correct, violations, rule)
    if any(len(values) < rule["trials"] for values in times.values()):
        return "unknown", scores
    required = scores[control][0] + comparison["minimum_gain_in_successes"]
    eligible = {arm: hits for arm, (hits, result) in scores.items()
                if arm != control and result == "met" and hits >= required}
    if not eligible:
        return "retain", scores
    best = [arm for arm in eligible if eligible[arm] == max(eligible.values())]
    return best[0] if len(best) == 1 else "tie", scores


def main():
    data = json.loads(Path(__file__).with_name("study-group.json").read_text(encoding="utf-8"))
    comparison, rule = data["comparison"], data["outcome"]
    print("Synthetic rehearsal only. No real trials, agent calls, builds or promotions.")
    cases = comparison["cases"]
    require(len({case["id"] for case in cases}) == len(cases) == rule["trials"], "Case count")
    for case in cases:
        common = sorted(set.intersection(*map(set, case["rows"])))
        require(common == case["common"], case["id"])
    checks = []
    for version in data["iterations"]:
        checks.extend(version["new_checks"])
        validate_checks(checks)
        print(version["release"], len(checks), "HTTP checks validated")
    grid = comparison["grid_candidate"]
    validate_checks(grid["checks"])
    print(grid["release"], len(grid["checks"]), "HTTP checks validated")
    for case in data["outcome_cases"]:
        _, result = score(case["seconds"], case["correct_unaided"], case["false_unanimity"], rule)
        require(result == case["expect"], str(case))
    for scenario in comparison["rehearsals"]:
        actual, scores = rehearse(comparison, scenario, rule)
        require(actual == scenario["expect"], f"{scenario['case']} returned {actual}")
        print(scenario["case"], "=>", actual, {arm: value[0] for arm, value in scores.items()})


if __name__ == "__main__":
    main()
