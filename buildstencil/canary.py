"""Run a temporary, network-isolated candidate beside the current release."""
import argparse
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time
from uuid import uuid4
from zipfile import ZipFile

from buildstencil.containers import docker, ContainerError
from buildstencil.deployments import Deployments, _local_engine
from buildstencil.mission_store import MissionStore
from buildstencil.operations import stage, assess, mission_report


def checked(*args, timeout=30):
    result = docker(*args, timeout=timeout)
    if result.returncode:
        raise ContainerError("Canary command failed: " + result.stderr[-400:])
    return result.stdout.strip()


def run(store, mid, version, *, context=None, samples=3, interval=5, preview=False):
    if not 1 <= samples <= 60 or not 1 <= interval <= 300:
        raise ValueError("Check samples and interval")
    _local_engine()
    prefix = []
    if context is not None:
        if preview or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,80}", context):
            raise ValueError("Remote rehearsal requires observed mode and a named SSH context")
        host = checked("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}")
        if not host.startswith("ssh://"):
            raise ValueError("Remote target must use SSH")
        prefix = ["--context", context]

    def guard():
        if preview:
            assessment = assess(mission_report(store, mid))
            for v in assessment["versions"]:
                if v["version"] == version and v["technical"] and assessment["decision"] != "stop_and_investigate":
                    return v["digest"]
        else:
            winner = Deployments(store)._observed_winner(mid)
            if winner["version"] == version:
                return winner["digest"]
        raise ValueError("Release no longer eligible")

    expected = guard()
    project = "stencil-canary-" + uuid4().hex
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        package = root / "release.zip"
        result = stage(store, mid, version, package, "preview" if preview else "recommended")
        if result["release"] != expected:
            raise ValueError("Staged release changed")
        source = root / "source"
        with ZipFile(package) as z:
            z.extractall(source)
        compose = source / "compose.yaml"
        config = json.loads(compose.read_text())
        service = config["services"]["app"]
        service.pop("image")
        service["restart"] = "no"
        if config.pop("volumes", None):
            service.pop("volumes")
            service["tmpfs"] = ["/data:rw,noexec,nodev,nosuid,size=16m,uid=65534,gid=65534,mode=0700"]
        compose.write_text(json.dumps(config), encoding="utf8")
        args = [*prefix, "compose", "-p", project, "-f", str(compose)]
        if guard() != expected:
            raise ValueError("Deployment authorization changed")
        readings = []
        try:
            checked(*args, "up", "--build", "-d", "--wait", "--wait-timeout", "90", timeout=240)
            cid = checked(*args, "ps", "-q", "app")
            if not re.fullmatch("[0-9a-f]{12,64}", cid):
                raise ValueError("Missing canary container")
            for i in range(samples):
                if i:
                    time.sleep(interval)
                if guard() != expected:
                    raise ValueError("Authorization revoked")
                checked(*prefix, "exec", cid, *service["healthcheck"]["test"][1:], timeout=10)
                readings.append("healthy")
        finally:
            checked(*args, "down", "--rmi", "local", timeout=90)
    return dict(release=expected, samples=readings, project=project, removed=True, traffic_switched=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--mission", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--context")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("Use an existing database")
    print(json.dumps(run(MissionStore(args.db), args.mission, args.version,
                         context=args.context, preview=args.preview), indent=2))
