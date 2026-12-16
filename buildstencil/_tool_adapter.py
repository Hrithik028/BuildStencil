"""Trusted test transport for standard-library tools. Works inside the offline container."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import subprocess
import sys
from threading import Timer

MODE = "cli"


class Adapter(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.respond(200 if self.path == "/healthz" else 404, {})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/run" or not 0 < size <= 8192:
                raise ValueError()
            text = json.loads(self.rfile.read(size))["input"]
            if not isinstance(text, str):
                raise ValueError()
            argv = ["tool.py"] if MODE == "cli" else [
                "-c", "import sys, tool; sys.stdout.write(tool.transform(sys.stdin.read()))"]
            with subprocess.Popen([sys.executable, "-B", *argv], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
                timer = Timer(1.5, process.kill)
                timer.start()
                try:
                    process.stdin.write(text.encode())
                    process.stdin.close()
                    result = process.stdout.read(8193)
                    if len(result) > 8192 or process.wait(timeout=1) != 0:
                        raise ValueError()
                finally:
                    timer.cancel()
                    if process.poll() is None:
                        process.kill()
            self.respond(200, {"output": result.decode()})
        except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired):
            self.respond(400, {})


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8000), Adapter).serve_forever()
