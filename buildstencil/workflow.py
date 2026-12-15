import difflib
import io
import json
from collections.abc import Callable
from dataclasses import dataclass
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from buildstencil.agents import AgentError, call_codex, validate_response


MAX_ATTEMPTS = 3
MAX_ARTIFACT_BYTES = 1_048_576
MAX_ARTIFACT_FILE_BYTES = 262_144
Agent = Callable[[str, dict], dict]


class ReplayError(ValueError):
    pass


@dataclass(frozen=True)
class VerifiedArtifact:
    source: str
    proposal: dict
    contract: dict
    independent: dict
    checks: list[dict]


def render_router(routes: dict) -> str:
    # The template owns the source. The agent supplies validated destinations.
    destinations = {category: routes[category] for category in ("billing", "access")}
    if "payroll" in routes:
        destinations["payroll"] = routes["payroll"]
    return (
        "from collections.abc import Mapping\n\n\n"
        f"DESTINATIONS = {destinations!r}\n\n\n"
        "def route_request(request: Mapping[str, object]) -> str:\n"
        "    category = request.get('category')\n"
        "    if not isinstance(category, str) or not category.strip():\n"
        "        return 'manual_review'\n"
        f"    return DESTINATIONS.get(category.strip().casefold(), {routes['unknown']!r})\n"
    )


def verify_router(source: str, contract: dict, independent: dict) -> list[dict]:
    from buildstencil.verifier import load_scenarios

    namespace: dict = {}
    exec(compile(source, "router.py", "exec"), namespace)
    route_request = namespace["route_request"]
    checks = []
    for case in load_scenarios(contract, independent):
        actual = route_request(case.request)
        checks.append(
            {
                "criterion_id": case.criterion_id,
                "example_id": case.example_id,
                "origin": case.origin,
                "input": case.request,
                "expected": case.expected,
                "actual": actual,
                "passed": actual == case.expected,
            }
        )
    return checks


def run_job(
    request: str, agent: Agent = call_codex, *, base: tuple[str, bytes] | None = None
) -> tuple[str, dict, bytes | None]:
    report = {"request": request, "attempts": []}
    if base is None:
        contract = read_demo_json("contract.json")
        independent = read_demo_json("independent_examples.json")
        baseline = demo_baseline()
    else:
        base_job_id, base_archive = base
        report["base_job_id"] = base_job_id
        try:
            previous = replay_artifact(base_archive)
        except ReplayError as error:
            report["error"] = f"Baseline verification failed: {error}"
            return "failed", report, None
        addition = read_demo_json("payroll_contract.json")
        contract = {
            "request": addition["request"],
            "criteria": [*previous.contract["criteria"], *addition["criteria"]],
        }
        independent = previous.independent
        baseline = previous.source
        report["added_criteria"] = [criterion["id"] for criterion in addition["criteria"]]

    context = {"request": request, "contract": contract}
    if base is not None:
        context.update(base_job_id=base_job_id, base_routes=previous.proposal)
    try:
        plan = validate_response("planner", agent("planner", context))
        report["plan"] = plan
        if not plan["in_scope"]:
            return "needs_input", report, None

        feedback = None
        for _ in range(MAX_ATTEMPTS):
            proposal = validate_response(
                "builder", agent("builder", {**context, "feedback": feedback}),
                follow_up=base is not None,
            )
            source = render_router(proposal)
            checks = verify_router(source, contract, independent)
            attempt = {"proposal": proposal, "checks": checks}
            report["attempts"].append(attempt)
            failures = [check for check in checks if not check["passed"]]
            if failures:
                feedback = {"failed_checks": failures}
                continue

            review = validate_response(
                "reviewer", agent("reviewer", {**context, "proposal": proposal, "checks": checks})
            )
            attempt["review"] = review
            if review["approved"]:
                artifact = package_router(source, contract, independent, report, baseline)
                return "ready", report, artifact
            feedback = {"review": review["explanation"]}
    except AgentError as error:
        report["error"] = str(error)
        return "failed", report, None

    report["error"] = f"No candidate passed verification and review after {MAX_ATTEMPTS} attempts"
    return "failed", report, None


def read_demo_json(name: str) -> dict:
    from buildstencil.verifier import DEMO_DIR

    return json.loads((DEMO_DIR / name).read_text(encoding="utf-8"))


def demo_baseline() -> str:
    from buildstencil.verifier import DEMO_DIR

    return (DEMO_DIR / "router_baseline.py").read_text(encoding="utf-8")


def router_patch(baseline: str, source: str, follow_up: bool) -> str:
    path = "router.py" if follow_up else "demo/router_baseline.py"
    return "".join(
        difflib.unified_diff(
            baseline.splitlines(keepends=True), source.splitlines(keepends=True),
            fromfile=f"a/{path}", tofile=f"b/{path}",
        )
    )


def package_router(
    source: str, contract: dict, independent: dict, report: dict, baseline: str
) -> bytes:
    follow_up = "base_job_id" in report
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as artifact:
        artifact.writestr("router.py", source)
        artifact.writestr("contract.json", json.dumps(contract, indent=2))
        artifact.writestr("independent_examples.json", json.dumps(independent, indent=2))
        artifact.writestr("report.json", json.dumps(report, indent=2))
        artifact.writestr("candidate.patch", router_patch(baseline, source, follow_up))
        if follow_up:
            artifact.writestr("baseline.py", baseline)
    return buffer.getvalue()


def read_artifact_file(archive: ZipFile, name: str) -> str:
    if archive.getinfo(name).file_size > MAX_ARTIFACT_FILE_BYTES:
        raise ReplayError(f"{name} exceeds the replay size limit")
    return archive.read(name).decode("utf-8")


def replay_artifact(data: bytes) -> VerifiedArtifact:
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ReplayError("Artifact exceeds the replay size limit")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            report = json.loads(read_artifact_file(archive, "report.json"))
            contract = json.loads(read_artifact_file(archive, "contract.json"))
            independent = json.loads(read_artifact_file(archive, "independent_examples.json"))
            if not isinstance(independent, dict):
                raise ReplayError("Independent examples must be grouped by criterion ID")
            source = read_artifact_file(archive, "router.py")
            patch = read_artifact_file(archive, "candidate.patch")
            follow_up = "base_job_id" in report
            baseline = read_artifact_file(archive, "baseline.py") if follow_up else demo_baseline()

        final_attempt = report["attempts"][-1]
        proposal = validate_response("builder", final_attempt["proposal"], follow_up=follow_up)
        if source != render_router(proposal):
            raise ReplayError("Saved router does not match the validated routing proposal")
        if patch != router_patch(baseline, source, follow_up):
            raise ReplayError("Saved patch does not match the baseline and router")
        if final_attempt["review"]["approved"] is not True:
            raise ReplayError("Saved candidate was not approved")
        checks = verify_router(source, contract, independent)
        if (
            not checks
            or checks != final_attempt["checks"]
            or not all(check["passed"] for check in checks)
        ):
            raise ReplayError("Replayed checks do not match the approved verification results")
    except ReplayError:
        raise
    except (BadZipFile, CompressionError, IndexError, KeyError, RuntimeError, TypeError, ValueError) as error:
        raise ReplayError("Artifact is missing valid verification evidence") from error
    return VerifiedArtifact(source, proposal, contract, independent, checks)
