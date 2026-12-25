"""Exercise sealed HTTP adapter fixtures twice against the local Docker engine."""
import argparse
import json
from hashlib import sha256

from buildstencil.containers import docker, ensure_runtime, verify_http_project, RUN_OPTIONS
from buildstencil.deployments import _local_engine
from buildstencil.projects import checks_passed, load_project, package_project
from buildstencil.runtimes import IMAGES, runtime_dockerfile


FIXTURES = {
    "python": ("app.py", """
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import os, json

class Probe(BaseHTTPRequestHandler):
    def do_GET(self):
        data = dict(readonly=not os.access('/app', os.W_OK),
                    isolated=len(Path('/proc/net/route').read_text().splitlines()) == 1,
                    uid=os.getuid(), path=self.path)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
HTTPServer(('0.0.0.0',8000), Probe).serve_forever()
"""),
    "node": ("app.js", """
const fs = require('node:fs');
require('node:http').createServer((req,res)=>{
  let readonly=false;
  try { fs.accessSync('/app',fs.constants.W_OK); }
  catch(e) { readonly=['EACCES','EROFS'].includes(e.code); }
  const isolated=fs.readFileSync('/proc/net/route','utf8').trim().split('\\n').length===1;
  res.end(JSON.stringify({readonly,isolated,uid:process.getuid(),path:req.url}));
}).listen(8000,'0.0.0.0');
""")
}


def image_id(runtime):
    result = docker("image", "inspect", IMAGES[runtime], "--format", "{{.Id}}")
    if result.returncode or not result.stdout.strip().startswith("sha256:"):
        raise ValueError("Missing prepared image")
    return result.stdout.strip()


def manifest(runtime):
    entry, source = FIXTURES[runtime]
    return dict(format=1, runtime=runtime, entrypoint=entry, image=image_id(runtime),
                probe_image=image_id("python"), dependencies="builtins-only",
                fixture=sha256(source.encode()).hexdigest(), health="/healthz",
                dockerfile=sha256(runtime_dockerfile(runtime).encode()).hexdigest(),
                isolation=list(RUN_OPTIONS), network="none", archive="project-v1")


def qualify(runtime):
    _local_engine()
    ensure_runtime(runtime)
    spec = manifest(runtime)
    entry, source = FIXTURES[runtime]
    files = {entry: source}
    checks = [
        dict(id=name, method="GET", path="/" + name, status=200,
             body_json="", body_contains=[], json_nonempty=[], json_equals=json.dumps(expected))
        for name, expected in (("identity", dict(uid=65534, path="/identity")),
                               ("sandbox", dict(readonly=True, isolated=True)))
    ]
    receipts = []
    for _ in range(2):
        results = verify_http_project(files, checks)
        if not checks_passed(results, checks) or manifest(runtime) != spec:
            raise ValueError("Unstable runtime or failed sandbox checks")
        normalized = [(row["id"], row["status"]) for row in results]
        receipts.append(normalized)
        report = dict(plan=dict(checks=checks), attempts=[
            dict(checks=results, review=dict(approved=True, explanation="Built-in fixture only"))])
        archive = package_project(files, report)
        files, saved = load_project(archive)
        if saved != report or files != {entry: source}:
            raise ValueError("Archive round trip changed the fixture")
    if receipts[0] != receipts[1]:
        raise ValueError("Inconsistent independent replay")
    return dict(manifest=spec, runs=receipts, verdict="fixture_passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", choices=tuple(FIXTURES), nargs="+")
    print(json.dumps([qualify(name) for name in parser.parse_args().runtime], indent=2))
