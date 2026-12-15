import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from demo import router_baseline, router_correct, router_faulty


DEMO_DIR = Path(__file__).resolve().parents[1] / "demo"
ROUTERS = {
    "baseline": router_baseline.route_request,
    "correct": router_correct.route_request,
    "faulty": router_faulty.route_request,
}
Router = Callable[[Mapping[str, object]], str]


@dataclass(frozen=True)
class Scenario:
    criterion_id: str
    rule: str
    example_id: str
    origin: str
    request: dict[str, object]
    expected: str


@dataclass(frozen=True)
class Outcome:
    passed: bool
    actual: str | None = None
    error: str | None = None


def load_demo() -> tuple[str, list[Scenario]]:
    contract = json.loads((DEMO_DIR / "contract.json").read_text(encoding="utf-8"))
    independent = json.loads(
        (DEMO_DIR / "independent_examples.json").read_text(encoding="utf-8")
    )
    return contract["request"], load_scenarios(contract, independent)


def load_scenarios(contract: dict, independent: dict) -> list[Scenario]:
    scenarios = []
    for criterion in contract["criteria"]:
        criterion_id = criterion["id"]
        example_groups = {
            "contract": criterion["examples"],
            "independent": independent.get(criterion_id, []),
        }
        for origin, examples in example_groups.items():
            for example in examples:
                scenarios.append(
                    Scenario(
                        criterion_id=criterion_id,
                        rule=criterion["rule"],
                        example_id=example["id"],
                        origin=origin,
                        request=example["input"],
                        expected=example["expected"],
                    )
                )
    return scenarios


class RouterChecks:
    def __init__(self, scenarios: list[Scenario]) -> None:
        self.scenarios = scenarios
        self.outcomes: dict[tuple[str, str], Outcome] = {}

    def pytest_generate_tests(self, metafunc: pytest.Metafunc) -> None:
        if "scenario" in metafunc.fixturenames:
            metafunc.parametrize(
                "scenario",
                self.scenarios,
                ids=[f"{case.criterion_id}-{case.example_id}" for case in self.scenarios],
            )
            metafunc.parametrize("router_name", list(ROUTERS))

    @pytest.fixture
    def recorded_outcomes(self) -> dict[tuple[str, str], Outcome]:
        return self.outcomes


def verify_demo(scenarios: list[Scenario]) -> dict[tuple[str, str], Outcome]:
    checks = RouterChecks(scenarios)
    suite = Path(__file__).with_name("_router_checks.py")
    status = pytest.main(["-q", "--tb=no", str(suite)], plugins=[checks])
    if status not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED):
        raise RuntimeError(f"pytest stopped before completing verification (exit {status})")

    expected_keys = {
        (router_name, case.example_id) for router_name in ROUTERS for case in scenarios
    }
    if len(expected_keys) != len(ROUTERS) * len(scenarios):
        raise RuntimeError("Demo example IDs must be unique")
    if checks.outcomes.keys() != expected_keys:
        raise RuntimeError("pytest did not record an outcome for every router and example")
    return checks.outcomes
