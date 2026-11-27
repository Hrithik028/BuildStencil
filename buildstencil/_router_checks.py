from copy import deepcopy

from buildstencil.verifier import ROUTERS, Outcome, Scenario


def test_router_satisfies_criterion(
    scenario: Scenario,
    router_name: str,
    recorded_outcomes: dict[tuple[str, str], Outcome],
) -> None:
    try:
        actual = ROUTERS[router_name](deepcopy(scenario.request))
    except Exception as error:
        outcome = Outcome(passed=False, error=f"{type(error).__name__}: {error}")
    else:
        outcome = Outcome(passed=actual == scenario.expected, actual=actual)

    recorded_outcomes[router_name, scenario.example_id] = outcome
    assert outcome.passed, (
        f"{scenario.criterion_id} with {scenario.request!r}: "
        f"expected {scenario.expected!r}, got {outcome.error or repr(outcome.actual)}"
    )
