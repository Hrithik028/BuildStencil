"""Acceptance examples for the first BuildStencil comparison protocol."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from buildstencil.outcomes import Policy, Trial, compare


EXAMPLE = json.loads(
    (Path(__file__).parents[1] / "docs/examples/study-group.json").read_text(encoding="utf-8")
)
PLAN = EXAMPLE["comparison"]
RULE = EXAMPLE["outcome"]
REFS = {"manual": "chat-v1", "A": "V1", "B": "B1"}
OBSERVED_AT = "2026-12-14T02:00:00Z"
POLICY = Policy(
    protocol_id=PLAN["protocol"], source="synthetic", control=PLAN["control"],
    methods=REFS,
    answers={c["id"]: c["common"] or ["none"] for c in PLAN["cases"]},
    required_successes=RULE["required_successes"], seconds_per_success=RULE["seconds_per_success"],
    minimum_gain=PLAN["minimum_gain_in_successes"],
)


def rows(method, seconds, *, source="synthetic", correct=None, violation=None):
    assert len(seconds) <= len(POLICY.answers)
    result = []
    for i, (case, elapsed) in enumerate(zip(POLICY.answers, seconds)):
        key = f"{method}-{case}"
        wrong = i == violation or (correct is not None and not correct[i])
        result.append(Trial(
            protocol_id=POLICY.protocol_id, trial_id=key, participant_ref="person-" + key,
            method=method, artifact_ref=REFS[method], case_id=case, elapsed_seconds=elapsed,
            answer="invalid" if wrong else POLICY.answers[case][0], assisted=False,
            violation=i == violation, status="answered", source=source,
            observed_at=OBSERVED_AT if source == "observed" else None,
        ))
    return result


def baseline(source="synthetic"):
    return [row for method, times in PLAN["synthetic_scores_in_case_order"].items()
            for row in rows(method, times, source=source)]


@pytest.mark.parametrize("scenario", PLAN["rehearsals"], ids=lambda s: s["case"])
def test_rehearsals(scenario):
    times = PLAN["synthetic_scores_in_case_order"] | scenario.get("replace_seconds", {})
    trials = [row for method, seconds in times.items()
              for row in rows(method, seconds, violation=(
                  1 if scenario.get("false_unanimity", {}).get(method) else None
              ))]
    verified = {k: v for k, v in REFS.items() if k not in scenario.get("unverified", [])}
    result = compare(POLICY, trials, verified=verified)
    assert (result.winner or result.decision) == scenario["expect"]
    assert result.promotion is None
    assert result.source == "synthetic"
    assert result.reason
    if scenario["case"] == "guardrail":
        assert result.scores["A"].successes == 4
        assert "guardrail" in result.scores["A"].reasons
    if scenario["case"] == "missing":
        assert result.scores["B"].missing == ("multiple", "duplicate", "late")


@pytest.mark.parametrize("case", EXAMPLE["outcome_cases"], ids=lambda c: c["expect"])
def test_individual_outcomes(case):
    trials = rows("A", case["seconds"], correct=case["correct_unaided"],
                  violation=4 if case["false_unanimity"] else None)
    result = compare(POLICY, trials, verified=REFS)
    assert result.scores["A"].outcome == case["expect"]
    assert result.decision == "unknown"


def test_only_observed_evidence_can_support_promotion():
    policy = replace(POLICY, source="observed")
    trials = baseline("observed")
    result = compare(policy, trials, verified=REFS)
    assert result.winner == result.promotion == "A"
    assert result.scores["A"].gain == 2
    assert result == compare(policy, list(reversed(trials)), verified=REFS)
    for row in (replace(trials[0], observed_at=None), replace(trials[0], source="synthetic")):
        with pytest.raises(ValueError):
            compare(policy, [row, *trials[1:]], verified=REFS)


def test_guardrail_reported_even_before_all_slots_are_filled():
    result = compare(POLICY, rows("B", [25], violation=0), verified=REFS)
    assert result.decision == "unknown"
    assert result.scores["B"].outcome == "missed"
    assert result.scores["B"].violations == 1
    assert result.scores["A"].outcome == "unknown"


@pytest.mark.parametrize(("change", "expected"), [
    ({"elapsed_seconds": 60}, 1), ({"elapsed_seconds": 60.01}, 0),
    ({"answer": "thu"}, 1), ({"answer": "wrong"}, 0), ({"assisted": True}, 0),
    ({"status": "timeout", "answer": None}, 0), ({"status": "crash", "answer": None}, 0),
])
def test_trial_scoring(change, expected):
    trial = replace(rows("A", [10, 10, 10])[2], **change)
    score = compare(POLICY, [trial], verified=REFS).scores["A"]
    assert score.successes == expected
    assert len(score.missing) == 4


def test_interruptions_can_be_replaced_but_failure_cannot():
    trials = baseline()
    removed = replace(trials[0], status="withdrawn", answer=None)
    partial = compare(POLICY, [removed, *trials[1:]], verified=REFS)
    assert partial.decision == "unknown"
    substitute = replace(trials[0], trial_id="replacement", participant_ref="new-person")
    score = compare(POLICY, [removed, substitute, *trials[1:]], verified=REFS).scores["manual"]
    assert score.excluded == 1 and score.replaced == 1
    with pytest.raises(ValueError):
        compare(POLICY, [replace(removed, status="crash"), substitute, *trials[1:]], verified=REFS)


@pytest.mark.parametrize("change", [
    {"trial_id": "manual-none"}, {"participant_ref": "person-manual-none"},
    {"case_id": "none"}, {"case_id": "unknown"}, {"method": "unassigned"},
    {"protocol_id": "different"}, {"source": "observed"}, {"assisted": "false"},
    {"elapsed_seconds": -1}, {"elapsed_seconds": True}, {"elapsed_seconds": float("inf")},
    {"elapsed_seconds": float("nan")}, {"status": "skipped"}, {"artifact_ref": "other"},
])
def test_invalid_observation_cannot_change_decision(change):
    trials = baseline()
    trials[0] = replace(trials[0], **change)
    with pytest.raises(ValueError):
        compare(POLICY, trials, verified=REFS)


@pytest.mark.parametrize("change", [
    {"required_successes": 6}, {"required_successes": 0}, {"minimum_gain": 0},
    {"minimum_gain": True}, {"seconds_per_success": 0}, {"answers": {}},
    {"control": "unassigned"}, {"source": "unknown"},
])
def test_invalid_policy(change):
    with pytest.raises(ValueError):
        compare(replace(POLICY, **change), [], verified=REFS)


def test_unknown_artifact_blocks_comparison():
    result = compare(POLICY, baseline(), verified=REFS | {"B": "changed"})
    assert result.decision == "blocked" and result.winner is None
    assert "unverified" in result.scores["B"].reasons


def test_control_violation_cannot_retain_unsafe_incumbent():
    trials = baseline()
    trials[0] = replace(trials[0], violation=True)
    result = compare(replace(POLICY, required_successes=5), trials, verified=REFS)
    assert result.decision == "withdraw"
    assert result.promotion is None
