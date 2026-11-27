import argparse
import sys
from pathlib import Path

from buildstencil.report import write_reports
from buildstencil.verifier import load_demo, verify_demo


EXPECTED_FAILURES = {
    "baseline": {"billing", "access", "normalized-billing", "normalized-access"},
    "correct": set(),
    "faulty": {"unknown-facilities", "unknown-procurement"},
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify three operations router fixtures.")
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/v0.1"))
    args = parser.parse_args()

    try:
        request, scenarios = load_demo()
        outcomes = verify_demo(scenarios)
        write_reports(args.output_dir, request, scenarios, outcomes)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"BuildStencil verification error: {error}", file=sys.stderr)
        return 2

    print(f"Reports: {args.output_dir.resolve()}")
    for router_name, expected in EXPECTED_FAILURES.items():
        failed = {
            example_id
            for (router, example_id), outcome in outcomes.items()
            if router == router_name and not outcome.passed
        }
        if failed != expected:
            print(
                f"{router_name}: expected failing examples {sorted(expected)}, "
                f"observed {sorted(failed)}",
                file=sys.stderr,
            )
            return 1

    print("Demo passed: the correct candidate passed and the verifier caught the seeded fallback regression.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
