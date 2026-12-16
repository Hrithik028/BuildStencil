import io
import json
import re
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from buildstencil.agents import AgentError, call_codex, validate_response
from buildstencil.containers import ContainerError, ensure_runtime, verify_http_project
from buildstencil.runtimes import detect_runtime, runtime_dockerfile, runtime_prompt
from buildstencil.workflow import Agent, MAX_ARTIFACT_BYTES, MAX_ATTEMPTS, ReplayError, read_artifact_file


RUNTIME = runtime_prompt("python")
FILE_PATH = re.compile(r"(?:[a-z][a-z0-9_-]*/)*[a-z][a-z0-9_-]*\.(?:py|html|css|js|json|md|txt)")
CHECK_ID = re.compile(r"[a-z][a-z0-9_-]{0,59}")
HTTP_PATH = re.compile(r"/(?!/)[a-zA-Z0-9_./?&=%+~:-]{0,159}")
CHECK_FIELDS = {
    "id", "method", "path", "body_json", "status", "body_contains", "json_equals", "json_nonempty",
}
WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *[f"com{i}" for i in range(1, 10)],
                    *[f"lpt{i}" for i in range(1, 10)]}


def validate_files(entries: object) -> dict[str, str]:
    if not isinstance(entries, list) or not 1 <= len(entries) <= 16:
        raise AgentError("A project must include 1 to 16 files")
    files = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.keys() != {"path", "contents"}:
            raise AgentError("Each project file needs a path and contents")
        path, contents = entry["path"], entry["contents"]
        if (
            not isinstance(path, str)
            or len(path) > 128
            or not FILE_PATH.fullmatch(path)
            or any(part.split(".")[0] in WINDOWS_RESERVED for part in PurePosixPath(path).parts)
            or path in files
        ):
            raise AgentError("Project file paths must be unique, lower-case, and within the project")
        try:
            if not isinstance(contents, str) or len(contents.encode("utf-8")) > 32_768:
                raise AgentError("Each project file must contain at most 32 KiB of UTF-8 text")
        except UnicodeEncodeError as error:
            raise AgentError("Project file contains invalid UTF-8 text") from error
        files[path] = contents
    entry = "app.py" if "app.py" in files else "app.js"
    if not files.get(entry, "").strip() or sum(len(v.encode("utf-8")) for v in files.values()) > 150_000:
        raise AgentError("The project must include app.py or app.js and fit within 150 KB")
    return files


def validate_checks(checks: object) -> list[dict]:
    if not isinstance(checks, list) or not 2 <= len(checks) <= 8:
        raise AgentError("Define between two and eight HTTP acceptance checks")
    ids = {"startup"}
    requests = set()
    successful = False
    for check in checks:
        if not isinstance(check, dict) or check.keys() != CHECK_FIELDS:
            raise AgentError("Acceptance check fields do not match the HTTP schema")
        identifier, method, path, status = (check[key] for key in ("id", "method", "path", "status"))
        if (
            not isinstance(identifier, str) or not CHECK_ID.fullmatch(identifier) or identifier in ids
            or method not in ("GET", "POST")
            or not isinstance(path, str) or not HTTP_PATH.fullmatch(path) or path.split("?")[0] == "/healthz"
            or type(status) is not int or not 200 <= status <= 599
        ):
            raise AgentError("Each check requires a unique ID, local path, method, and HTTP status")
        ids.add(identifier)
        for key in ("body_contains", "json_nonempty"):
            values = check[key]
            if not isinstance(values, list) or len(values) > 5 or any(
                not isinstance(item, str) or not item.strip() or len(item) > 200 for item in values
            ):
                raise AgentError(f"{key} must contain up to five non-empty strings")
        body = check["body_json"]
        equals = check["json_equals"]
        try:
            if not isinstance(body, str) or not isinstance(equals, str) or len(body) + len(equals) > 4096:
                raise ValueError()
            canonical_body = json.dumps(json.loads(body), sort_keys=True, allow_nan=False) if body else ""
            expected_values = json.loads(equals or "{}")
            if not isinstance(expected_values, dict) or (body and method == "GET"):
                raise ValueError()
            json.dumps(expected_values, allow_nan=False)
        except (ValueError, RecursionError) as error:
            raise AgentError("Check bodies must be JSON and expected fields must form a JSON object") from error
        requests.add((method, path, canonical_body))
        if 200 <= status < 300 and (check["body_contains"] or check["json_nonempty"] or expected_values):
            successful = True
    if len(requests) < 2 or not successful:
        raise AgentError("Check distinct requests and assert something about a successful response body")
    return checks


def run_project(
    request: str, agent: Agent = call_codex, *,
    prepare=ensure_runtime, verify=verify_http_project,
) -> tuple[str, dict, bytes | None]:
    report = {"request": request, "kind": "project", "attempts": []}
    context = {"request": request, "runtime": RUNTIME}
    try:
        prepare()
        plan = validate_response("project_planner", agent("project_planner", context))
        report["plan"] = plan
        if not plan["in_scope"]:
            return "needs_input", report, None
        checks = validate_checks(plan["checks"])
        feedback = None
        for _ in range(MAX_ATTEMPTS):
            attempt = {}
            report["attempts"].append(attempt)
            try:
                proposed = validate_response(
                    "project_builder", agent("project_builder", {**context, "checks": checks, "feedback": feedback})
                )
                files = validate_files(proposed["files"])
            except AgentError as error:
                feedback = {"error": str(error)}
                attempt.update(feedback)
                continue

            results = verify(files, checks)
            attempt["checks"] = results
            if not checks_passed(results, checks):
                feedback = {"failed_checks": [item for item in results if not item["passed"]]}
                continue
            review = validate_response("project_reviewer", agent("project_reviewer", {
                **context, "checks": checks, "results": results, "files": files,
            }))
            attempt["review"] = review
            if review["approved"]:
                return "ready", report, package_project(files, report)
            feedback = {"review": review["explanation"]}
    except (AgentError, ContainerError) as error:
        report["error"] = str(error)
        return "failed", report, None

    report["error"] = f"No project passed verification and review after {MAX_ATTEMPTS} attempts"
    return "failed", report, None


def checks_passed(results: list[dict], checks: list[dict]) -> bool:
    return (
        [item["id"] for item in results] == ["startup", *[check["id"] for check in checks]]
        and all(item["passed"] is True for item in results)
    )


def package_project(files: dict[str, str], report: dict) -> bytes:
    files = validate_files([{"path": k, "contents": v} for k, v in files.items()])
    runtime = detect_runtime(files)
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("Dockerfile", runtime_dockerfile(runtime))
        manifest = {"format": 1, "files": list(files), "runtime": runtime}
        archive.writestr("project.json", json.dumps(manifest, indent=2))
        archive.writestr("report.json", json.dumps(report, indent=2))
        for path, contents in files.items():
            archive.writestr(f"project/{path}", contents)
    return buffer.getvalue()


def load_project(data: bytes) -> tuple[dict[str, str], dict]:
    try:
        if len(data) > MAX_ARTIFACT_BYTES:
            raise ReplayError("Project archive exceeds the replay size limit")
        with ZipFile(io.BytesIO(data)) as archive:
            manifest = json.loads(read_artifact_file(archive, "project.json"))
            if (type(manifest["format"]) is not int or manifest["format"] != 1
                    or not isinstance(manifest["files"], list) or len(manifest["files"]) > 16):
                raise ReplayError("Unsupported project manifest")
            files = validate_files([
                {"path": path, "contents": read_artifact_file(archive, f"project/{path}")}
                for path in manifest["files"]
            ])
            expected = {"project.json", "report.json", "Dockerfile", *(f"project/{path}" for path in files)}
            if len(archive.namelist()) != len(expected) or set(archive.namelist()) != expected:
                raise ReplayError("Unexpected or duplicate project archive entries")
            runtime = detect_runtime(files)
            if manifest.get("runtime", "python") != runtime:
                raise ReplayError("Saved runtime differs from the application files")
            if read_artifact_file(archive, "Dockerfile") != runtime_dockerfile(runtime):
                raise ReplayError("Saved Dockerfile does not match the project runtime")
            report = json.loads(read_artifact_file(archive, "report.json"))
        checks = validate_checks(report["plan"]["checks"])
        final = report["attempts"][-1]
        if "challenge" in report["plan"]:
            challenge = validate_checks(report["plan"]["challenge"])
            if not checks_passed(final["challenge"], challenge):
                raise ReplayError("Project archive has no passing challenge")
        if final["review"]["approved"] is not True or not checks_passed(final["checks"], checks):
            raise ReplayError("Project archive has no passing review")
        return files, report
    except ReplayError:
        raise
    except ContainerError as error:
        raise ReplayError(str(error)) from error
    except (BadZipFile, IndexError, KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        raise ReplayError("Invalid project verification archive") from error


def replay_project(data: bytes, *, verify=None) -> list[dict]:
    files, report = load_project(data)
    checks = report["plan"]["checks"]
    try:
        if verify is None:
            ensure_runtime()
            verify = verify_http_project
        results = verify(files, checks)
        if "challenge" in report["plan"]:
            extra = verify_http_project(files, report["plan"]["challenge"])
            if extra != report["attempts"][-1]["challenge"]:
                raise ReplayError("Independent challenge replay changed")
    except ContainerError as error:
        raise ReplayError(str(error)) from error
    if not checks_passed(results, checks) or results != report["attempts"][-1]["checks"]:
        raise ReplayError("Replayed checks differ from the approved results")
    return results
