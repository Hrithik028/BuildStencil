"""Rehearse stateless blue-green cutovers behind a single loopback gateway."""
import argparse
from contextlib import ExitStack
from http.server import HTTPServer
import json
from pathlib import Path
import time
from uuid import uuid4

from buildstencil.deployments import Deployments, DeploymentError, _Gateway, _local_engine, _runtime
from buildstencil.mission_store import MissionStore
from buildstencil.releases import replay_release


def serve(store, mid, blue, green, *, port=0, interval=15, announce=print, stop=lambda: False):
    """Keep both previews warm. Reject writes and never retry an in-flight request."""
    if blue == green or not 1 <= interval <= 300 or not 0 <= port <= 65535:
        raise ValueError("Choose distinct versions, a valid port and a 1–300 second interval")
    _local_engine()
    deployments = Deployments(store)
    targets = {}
    with ExitStack() as stack:
        for version in (blue, green):
            archive, proof = deployments._eligible(mid, version, "preview")
            if proof.get("runtime") == "sqlite":
                raise DeploymentError("persistent_data_requires_separate_migration")
            replay_release(archive, proof)
            fetch = stack.enter_context(_runtime(archive, "stencil-switch-" + uuid4().hex))
            targets[version] = (proof["digest"], fetch)

        server = stack.enter_context(HTTPServer(("127.0.0.1", port), _Gateway))
        server.origin = f"http://127.0.0.1:{server.server_port}"
        server.failed = False
        active = blue

        def request(version, path):
            digest, fetch = targets[version]
            deployments._eligible(mid, version, "preview", digest)
            response = fetch("GET", path)
            deployments._eligible(mid, version, "preview", digest)
            if response[0] >= 500:
                raise DeploymentError("server_error")
            return response

        def healthy(version):
            try:
                return request(version, "/healthz")[0] == 200
            except (RuntimeError, ValueError, LookupError, OSError):
                return False

        def forward(method, path, body):
            if method != "GET" or body:
                return 405, "text/plain", b"Read-only preview"
            return request(active, path)

        server.forward = forward
        if not healthy(blue):
            raise DeploymentError("baseline_unhealthy")
        phase = "baseline"
        while not stop():
            announce(dict(phase=phase, version=active, url=server.origin))
            deadline = time.monotonic() + interval
            while not stop() and not server.failed and time.monotonic() < deadline:
                server.timeout = min(0.25, max(0, deadline - time.monotonic()))
                server.handle_request()
            if stop():
                break
            if server.failed or not healthy(active):
                if active == blue or not healthy(blue):
                    raise DeploymentError("no_healthy_fallback")
                active, phase = blue, "rollback"
                server.failed = False
            elif phase == "baseline":
                if healthy(green):
                    active, phase = green, "candidate"
                else:
                    phase = "rejected"
            else:
                phase = "stable"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    parser.add_argument("mission")
    parser.add_argument("blue")
    parser.add_argument("green")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--interval", type=int, default=15)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("Use an existing mission database")
    serve(MissionStore(args.db), args.mission, args.blue, args.green,
          port=args.port, interval=args.interval, announce=lambda event: print(json.dumps(event), flush=True))
