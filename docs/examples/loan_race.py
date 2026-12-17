"""Independent concurrency drill against the two offline equipment APIs."""
import json
from pathlib import Path

from buildstencil.containers import docker, PYTHON_IMAGE, RUN_OPTIONS, verify_http_project
from buildstencil.projects import checks_passed, load_project
from buildstencil.releases import replay_release, sha


SCRIPT = """
from concurrent.futures import ThreadPoolExecutor
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError

def change(i):
    req = Request("http://127.0.0.1:8000/loan", json.dumps({"key":"Tripod" if i%2 else "TRIPOD"}).encode(),
                  {"Content-Type":"application/json"})
    try:
        reply = urlopen(req, timeout=5)
    except HTTPError as exc:
        reply = exc
    with reply:
        return reply.code, json.load(reply)["count"]

with ThreadPoolExecutor(max_workers=10) as pool:
    results = list(pool.map(change, range(30)))
print(json.dumps(results))
"""


def race(path):
    archive = path.read_bytes()
    replay_release(archive, json.loads(path.with_suffix(".json").read_text()))
    files, report = load_project(archive)
    checks = report["plan"]["checks"]
    replies = []
    def submit(container):
        probe = docker("run", *RUN_OPTIONS, "--network", "container:" + container,
                       PYTHON_IMAGE, "python", "-I", "-c", SCRIPT, timeout=30)
        if probe.returncode:
            raise RuntimeError("Concurrency probe failed")
        replies.extend(json.loads(probe.stdout))
    results = verify_http_project(files, checks, browser=submit)
    if not checks_passed(results, checks) or len(replies) != 30:
        raise RuntimeError("Incomplete race")
    accepted = replies.count([201, 1])
    rejected = replies.count([409, 1])
    return dict(digest=sha(archive), accepted=accepted, duplicates=rejected,
                passed=accepted == 1 and rejected == 29)


if __name__ == "__main__":
    result = {arm:race(Path("artifacts/loan-pair")/arm/"release.zip") for arm in ("aided", "unaided")}
    print(json.dumps(result, indent=2))
    raise SystemExit(int(not all(r["passed"] for r in result.values())))
