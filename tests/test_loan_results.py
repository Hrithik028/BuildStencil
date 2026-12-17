import json
from pathlib import Path

from buildstencil.releases import sha
from docs.examples.stress import cases


def test_recorded_results_bind_to_distinct_releases():
    suite = json.loads(Path("tests/qa/loan.json").read_text())["loan"]
    race = json.loads(Path("docs/examples/loan-race-results.json").read_text())
    scored = json.loads(Path("docs/examples/loan-results.json").read_text())["problems"]["loan"]
    assert scored["contract"] == sha(json.dumps(suite["checks"], sort_keys=True).encode())
    for arm, name in suite["releases"].items():
        digest = sha((Path("artifacts") / name).read_bytes())
        assert race[arm]["digest"] == scored["releases"][arm]["digest"] == digest
        assert race[arm]["accepted"] + race[arm]["duplicates"] == 30
    assert race["aided"]["digest"] != race["unaided"]["digest"]


def test_stress_reproducible_cases_and_release_digests():
    report = json.loads(Path("docs/examples/stress-results.json").read_text())
    tasks = cases(report["seed"])
    assert tasks == cases(report["seed"])
    assert len(tasks) == 4
    for row in report["rows"]:
        inputs = {text for text, _ in tasks[row["task"]]}
        assert row["total"] == len(inputs) == 32
        assert sha((Path("artifacts") / row["release"]).read_bytes()) == row["digest"]
