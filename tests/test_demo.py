import json
import subprocess
import sys
from pathlib import Path


def test_demo_reports_the_seeded_regression(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "buildstencil", "--output-dir", str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr

    evidence = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert evidence["summary"] == {
        "baseline": {"passed": 6, "total": 10},
        "correct": {"passed": 10, "total": 10},
        "faulty": {"passed": 8, "total": 10},
    }

    regressions = [
        case for case in evidence["results"] if case["candidates"]["faulty"]["change"] == "Regression"
    ]
    assert {case["example_id"] for case in regressions} == {
        "unknown-facilities",
        "unknown-procurement",
    }
    for case in regressions:
        assert case["criterion_id"] == "R4"
        assert case["expected"] == case["baseline"]["actual"] == "manual_review"
        assert case["candidates"]["faulty"]["actual"] == "finance"
        assert case["candidates"]["correct"]["actual"] == "manual_review"

    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "| `manual_review` | `manual_review` | `finance` | Regression |" in report
