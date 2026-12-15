"""Local manual testing server for the reviewed example templates only."""
import json
import argparse
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from buildstencil.pilots import MODES, source


def handler(version):
    files = source(version)
    logic = {}
    exec(compile(files["logic.py"], "demo/pilot/" + version, "exec"), logic)

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, data, mime="application/json"):
            payload = data.encode("utf8")
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path == "/":
                self.respond(200, files["index.html"], "text/html")
            elif self.path == "/healthz":
                self.respond(200, '{"ok":true}')
            else:
                self.respond(404, "{}")

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", 0))
                if self.path != logic["ENDPOINT"] or not 0 < size <= 16384:
                    raise ValueError()
                result = logic["solve"](json.loads(self.rfile.read(size)))
                self.respond(200, json.dumps(result))
            except (ValueError, TypeError, AttributeError, RecursionError):
                self.respond(400, '{"error":"Invalid input"}')

    return Handler


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve reviewed templates for 30 minutes")
    parser.add_argument("--port", default=8741, type=int)
    for port, version in enumerate(MODES, parser.parse_args().port):
        server = ThreadingHTTPServer(("127.0.0.1", port), handler(version))
        Thread(target=server.serve_forever, daemon=True).start()
        print(version, f"http://127.0.0.1:{port}/", flush=True)
    time.sleep(1800)
