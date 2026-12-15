"""Single-use, loopback-only study sessions. No automatic submission or promotion."""
import argparse
import hashlib
import json
import random
import re
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
METHODS = ("manual", "A", "B")
TYPES = ("single", "empty", "multiple", "duplicates", "long")
LABEL = re.compile(r"(?:mon|tue|wed|thu|fri|sat|sun)-(?:[01][0-9]|2[0-3]):[0-5][0-9]")
INSTRUCTIONS = ("Here are the complete replies from a study group. Name one option everyone "
                "can attend, or say that there is none. Use the materials on the screen. "
                "Submit your first final answer.")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def key(rows):
    values = [set(r) for r in rows]
    return sorted(set.intersection(*values)) or ["none"]


def cases(seed):
    rng = random.Random(seed)
    pool = [f"{d}-{h:02}:{m}" for d in "mon tue wed thu fri sat sun".split()
            for h in range(8, 21) for m in ("00", "30")]
    templates = [
        [[0,1,2],[3,0],[0,2,4],[0,1]],
        [[0,1],[1,2],[0,2]],
        [[0,2,1],[1,0],[3,1,0,4],[1,0,2]],
        [[0,0,0,1],[0,2],[1,2]],
        [[0,1,2,3,4,5],[1,0,5,6],[2,3,4,0],[5,0,7,8],[3,1,7,0,8],[0,1,4,5],[8,3,5,0],[9,0,2,6]],
    ]
    out = {}
    for name, template in zip(TYPES, templates):
        labels = rng.sample(pool, 10)
        rows = [[labels[n] for n in group] for group in template]
        rng.shuffle(rows)
        for row in rows:
            rng.shuffle(row)
        out[name] = rows
    return out


def preview_origin(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
            or parsed.netloc != f"127.0.0.1:{parsed.port}" or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment):
        raise ValueError("Expected a loopback preview root")
    return f"http://127.0.0.1:{parsed.port}"


class Session:
    def __init__(self, rows, method, preview="", *, clock=time.monotonic, metadata=None):
        if method not in METHODS or not rows or any(
            not row or any(not LABEL.fullmatch(v) for v in row) for row in rows
        ):
            raise ValueError("Invalid method or study labels")
        self.rows, self.method, self.clock = rows, method, clock
        self.metadata = metadata
        self.preview = preview_origin(preview) if preview else ""
        if metadata is not None and (method != "manual") != bool(self.preview):
            raise ValueError("Check the preview for the assigned method")
        self.lock = threading.Lock()
        self.start = None
        self.record = None

    def act(self, action, body):
        with self.lock:
            if self.record is not None or not isinstance(body, dict):
                raise ValueError("Session closed or invalid data")
            if action == "start":
                if self.start is not None or body != {"consent": True} or body["consent"] is not True:
                    raise ValueError("Requires fresh agreement")
                self.start = self.clock()
                return {"replies": "\n".join(", ".join(row) for row in self.rows),
                        "preview": (self.preview or "demo") if self.method != "manual" else ""}
            if self.start is None or action not in ("withdraw", "finish", "timeout", "crash", "interrupted"):
                raise ValueError("Invalid state")
            elapsed = self.clock() - self.start
            answer = None
            if action == "withdraw":
                status, elapsed = "withdrawn", None
            elif action == "interrupted":
                status = "interrupted"
            elif elapsed >= 120:
                status, elapsed = "timeout", 120
            elif action == "crash":
                status = "crash"
            elif action == "finish":
                if not isinstance(body.get("answer"), str):
                    raise ValueError("Expected a label")
                answer = body["answer"].strip().lower()
                if answer != "none" and not LABEL.fullmatch(answer):
                    raise ValueError("Use one option or none")
                status = "answered"
            else:
                raise ValueError("Timer still running")
            self.record = {**(self.metadata or {}), "method": self.method,
                           "source": "pending_review" if self.metadata else "synthetic",
                           "status": status, "answer": answer, "elapsed_seconds": elapsed,
                           "ended_at": datetime.now(timezone.utc).isoformat()}
            return {"status": status}


def practice(seed, case_index, method):
    return Session(cases(seed)[TYPES[case_index]], method)


def field(config, participant, preview, archive):
    # Keep the signed observation boundary in the existing BuildStencil service.
    assignment = config["allocation"][participant]
    method, case = assignment["method"], assignment["case_id"]
    rows = config["cases"][case]
    if sorted(config["answers"][case]) != key(rows):
        raise ValueError("The frozen key does not match the task")
    binding = config["bindings"][method]
    if (config["source"] != "observed" or not config["lock_digest"]
            or config["control_instructions"] != INSTRUCTIONS):
        raise ValueError("Requires a locked observed allocation")
    if method != "manual":
        if not archive or digest(Path(archive).read_bytes()) != binding.removeprefix("sha256:"):
            raise ValueError("ZIP does not match locked assignment")
    elif archive or preview:
        raise ValueError("Manual instructions or setup changed")
    return Session(rows, method, preview, metadata={
        "participant_ref": participant, "artifact_ref": binding, "case_id": case,
        "protocol_id": config["protocol_id"], "lock_digest": config["lock_digest"]})


@contextmanager
def serve(session):
    route = "/" + secrets.token_urlsafe(24) + "/"
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_data(self, data, kind="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'; "
                "frame-src " + (session.preview or "'self'"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host") == host:
                if self.path == route:
                    page = (ROOT / "study.html").read_text(encoding="utf-8")
                    page = page.replace("@INSTRUCTIONS@", INSTRUCTIONS).replace("@MODE@",
                        "Supervised session" if session.metadata else "Practice session")
                    return self.send_data(page.encode(), "text/html")
                if self.path == route + "demo" and not session.metadata and session.method != "manual" and session.start is not None:
                    page = (ROOT / "practice.html").read_text(encoding="utf-8").replace("@METHOD@",session.method)
                    return self.send_data(page.encode(), "text/html")
            self.send_data(b"{}",status=404)

        def do_POST(self):
            try:
                if (self.headers.get("Host") != host or self.headers.get("Origin") != origin
                        or not self.path.startswith(route) or self.headers.get("Content-Type") != "application/json"):
                    return self.send_data(b"{}", status=403)
                length = int(self.headers["Content-Length"] or "0")
                if not 0 < length <= 512:
                    raise ValueError("Bad request length")
                payload = session.act(self.path[len(route):], json.loads(self.rfile.read(length)))
                self.send_data(json.dumps(payload).encode())
            except (ValueError, TypeError):
                self.send_data(b"{}", status=409)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        origin = "http://" + host
        worker = threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            yield origin + route, session
        finally:
            server.shutdown()
            worker.join()


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--practice", choices=METHODS)
    cli.add_argument("--case", type=int, choices=range(5), default=0)
    cli.add_argument("--prepare", type=Path)
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--participant")
    cli.add_argument("--archive", type=Path)
    cli.add_argument("--preview", default="")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if sum(bool(x) for x in (args.prepare, args.manifest, args.practice)) != 1:
        cli.error("Choose --prepare, --practice or --manifest")
    if args.prepare:
        samples = cases(secrets.randbits(128))
        with args.prepare.open("x", encoding="utf-8") as f:
            json.dump({"cases": samples, "answers": {k:key(v) for k,v in samples.items()},
                       "control_instructions": INSTRUCTIONS}, f, indent=2)
        return
    if args.practice:
        session = practice(secrets.randbits(128), args.case, args.practice)
    else:
        if not args.output or not args.participant or args.output.exists():
            cli.error("Choose an assigned participant and an unused private output path")
        session = field(json.loads(args.manifest.read_text(encoding="utf-8-sig")),
                        args.participant, args.preview, args.archive)
        if input("Observer has verified consent, allocation, task key and running release [type verified] ") != "verified":
            return
    collect(session, args.output)


def collect(session, output):
    with serve(session) as (url, _):
        print("Open once in a fresh private browser window", url, flush=True)
        while session.record is None:
            if session.start is not None and session.clock()-session.start >= 121:
                try:
                    session.act("timeout", {})
                except ValueError:
                    if not session.record:
                        raise
            time.sleep(.2)
        if output:
            with output.open("x", encoding="utf-8") as f:
                json.dump(session.record, f, indent=2)
        print("Session closed.",session.record["status"],flush=True)
        time.sleep(1)

if __name__ == "__main__":
    main()
