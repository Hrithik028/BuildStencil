"""M31 rehearsal with arithmetic oracles, never evidence of actual agent success."""
import random

import pytest

from buildstencil.cohort import KINDS, digest, freeze, score

REV = "a" * 40


def trial():
    cases = [dict(kind=kind, brief={"problem": f"Multiply by {i}"},
                  holdout=[dict(input=x, expected=x*i) for x in (7, -3)])
             for i, kind in enumerate(KINDS*3, 1)]
    plan = freeze(cases, REV, rng=random.Random(20261219))
    lock = digest(plan)
    rows = [dict(token=job["token"], revision=REV, lock=lock, run=str(i), calls=8, repairs=1,
                 interventions=0, violations=0, elapsed_ms=800, status="finished", replay=True,
                 artifact=digest(job), observations=[(i//2+1)*x for x in (7, -3)])
            for i, job in enumerate(plan["queue"])]
    return plan, rows, lock


def test_blinding_and_balanced_order():
    plan, rows, lock = trial()
    assert sum(j["history"] for j in plan["queue"][::2]) == 6
    assert all(set(p) == {"token", "inputs"} for p in plan["probes"])
    assert all("holdout" not in j["brief"] for j in plan["queue"])
    result = score(plan, rows[::-1], lock, REV)
    assert result == score(plan, rows, lock, REV)
    assert result["both"] == 12 and result["exact_p"] == 1
    assert result["technical"] == "qualified" and result["history_default"] is False
    assert result["participant_benefit"] == "unassessed"


def test_class_floor_even_when_ten_pass_and_crashes_count():
    plan, rows, lock = trial()
    aided = [row for row in rows if plan["key"][row["token"]]["arm"] == "history"]
    aided[0]["status"] = "crash"
    aided[4]["observations"] = [0, 0]
    result = score(plan, rows, lock, REV)
    assert result["arms"]["history"]["successes"] == 10
    assert result["technical"] == "hold"
    assert result["baseline_only"] == 2 and result["exact_p"] == 0.5


@pytest.mark.parametrize("change", [{"calls": 25}, {"repairs": 3}, {"violations": 1}])
def test_unsafe_arm_blocks_qualification(change):
    plan, rows, lock = trial()
    rows[3].update(change)
    assert score(plan, rows, lock, REV)["technical"] == "hold"


def test_missing_or_stale_data_cannot_qualify():
    plan, rows, lock = trial()
    for batch in (rows[:-1], rows[:-1]+rows[:1], rows[:-1]+[dict(rows[-1], calls=True)],
                  rows[:-1]+[dict(rows[-1], revision="b"*40)]):
        with pytest.raises(ValueError):
            score(plan, batch, lock, REV)
    plan["queue"][0]["history"] = None
    with pytest.raises(ValueError):
        score(plan, rows, lock, REV)
