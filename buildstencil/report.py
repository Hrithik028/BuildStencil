import json
from dataclasses import asdict
from pathlib import Path

from buildstencil.verifier import ROUTERS, Outcome, Scenario


def describe(outcome: Outcome) -> str:
    if outcome.error:
        return outcome.error
    return f"`{outcome.actual}`"


def compare(baseline: Outcome, candidate: Outcome) -> str:
    if candidate.passed == baseline.passed:
        return "Preserved" if candidate.passed else "Still failing"
    return "Fixed" if candidate.passed else "Regression"


def write_reports(
    output_dir: Path,
    request: str,
    scenarios: list[Scenario],
    outcomes: dict[tuple[str, str], Outcome],
) -> None:
    summary = {
        router: {
            "passed": sum(outcomes[router, case.example_id].passed for case in scenarios),
            "total": len(scenarios),
        }
        for router in ROUTERS
    }
    candidates = ("correct", "faulty")
    results = []
    for case in scenarios:
        baseline = outcomes["baseline", case.example_id]
        results.append(
            {
                **asdict(case),
                "baseline": asdict(baseline),
                "candidates": {
                    name: {
                        **asdict(outcomes[name, case.example_id]),
                        "change": compare(baseline, outcomes[name, case.example_id]),
                    }
                    for name in candidates
                },
            }
        )

    lines = [
        "# Operations router verification",
        "",
        f"> {request}",
        "",
        "| Implementation | Examples passed |",
        "| --- | ---: |",
    ]
    for name, totals in summary.items():
        lines.append(f"| {name.title()} | {totals['passed']}/{totals['total']} |")

    for name in candidates:
        lines.extend(
            [
                "",
                f"## {name.title()} candidate against baseline",
                "",
                "| Criterion | Example | Source | Input | Expected | Baseline | Candidate | Change |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        ordered = sorted(scenarios, key=lambda case: outcomes[name, case.example_id].passed)
        for case in ordered:
            baseline = outcomes["baseline", case.example_id]
            candidate = outcomes[name, case.example_id]
            lines.append(
                f"| {case.criterion_id} · {case.rule} | {case.example_id} | {case.origin} | "
                f"`{json.dumps(case.request)}` | `{case.expected}` | {describe(baseline)} | "
                f"{describe(candidate)} | {compare(baseline, candidate)} |"
            )

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "results.json").write_text(
        json.dumps({"request": request, "summary": summary, "results": results}, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
