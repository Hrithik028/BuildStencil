"""Stateless demo server. Run with python app.py inside the packaged project."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from logic import ENDPOINT, solve


class Page(BaseHTTPRequestHandler):
    def send(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/healthz":
            self.send(200, {"ok": True})
        elif self.path == "/":
            self.send(200, Path(__file__).with_name("index.html").read_bytes(), "text/html")
        else:
            self.send(404, {"error": "Page unavailable"})

    def do_POST(self):
        if self.path != ENDPOINT:
            self.send(404, {"error": "Page unavailable"})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                raise ValueError()
            result = solve(json.loads(self.rfile.read(size)))
        except (ValueError, AttributeError, TypeError, OverflowError, RecursionError):
            self.send(400, {"error": "Check each entry and try again."})
        else:
            self.send(200, result)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Page).serve_forever()
