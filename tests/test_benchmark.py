import json
from pathlib import Path

import pytest

from buildstencil import benchmark


def suite():
    return json.loads((Path(__file__).parent / "qa/benchmark.json").read_text())


def test_missing_projects_stay_in_denominator(tmp_path):
    result = benchmark.evaluate(tmp_path, suite())
    assert result["solved"] == result["passed"] == 0
    assert result["total"] == 11
    assert sum(result["paired"].values()) == 0


def test_paired_same_checks(tmp_path, monkeypatch):
    case = suite()["books"]
    case["releases"] = dict(aided="new.zip", unaided="base.zip")
    seen = []
    def run(path, checks):
        seen.append(checks)
        return dict(passed=path.name == "new.zip")
    monkeypatch.setattr(benchmark, "run_one", run)
    result = benchmark.evaluate(tmp_path, dict(books=case))
    assert seen == [case["checks"]] * 2
    assert result["paired"]["aided_only"] == result["passed"] == result["solved"] == 1
    monkeypatch.setattr(benchmark, "run_one", lambda *_: dict(passed=False, error="missing"))
    with pytest.raises(ValueError, match="incomplete"):
        benchmark.evaluate(tmp_path, dict(books=case))


@pytest.mark.parametrize("arms", [
    {"aided":"a.zip"}, {"a":"a.zip","b":"a.zip"}, {"a":"../a.zip"}, {"a":"a.py"}, {},
])
def test_invalid_suite(tmp_path, arms):
    with pytest.raises(ValueError):
        benchmark.evaluate(tmp_path, {"books":dict(suite()["books"], releases=arms)})
