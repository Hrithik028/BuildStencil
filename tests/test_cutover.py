from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from urllib.request import urlopen
from urllib.error import HTTPError
import os

import pytest

from buildstencil.cutover import serve
from buildstencil.mission_store import MissionStore
from buildstencil.releases import Releases, verify_candidate


APP = """from http.server import HTTPServer, BaseHTTPRequestHandler
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(500 if self.path == '/fault' else 200)
        self.send_header('Content-Type','text/plain')
        self.end_headers()
        self.wfile.write(b'VERSION')
HTTPServer(('0.0.0.0',8000), Handler).serve_forever()
"""


@pytest.mark.skipif(os.getenv("BUILDSTENCIL_LIVE_SMOKE") != "1", reason="Requires Docker")
def test_live_switch_and_rollback(tmp_path):
    store = MissionStore(tmp_path / "db")
    mid = store.create(dict(problem="Read-only preview", request_id="start"))["id"]
    releases = Releases(store)
    for label in ("blue", "green"):
        checks = [dict(id=key, method="GET", path="/"+key, body_json="", status=200,
                       json_equals="", json_nonempty=[], body_contains=[label]) for key in ("one","two")]
        package = verify_candidate({"app.py":APP.replace("VERSION", label)},
                                   dict(kind="api", checks=checks, journey=[]),
                                   lambda *_: dict(approved=True, explanation="Controlled fault fixture"))
        releases.save(mid, label, package, revision=1)
    stop, events = Event(), Queue()
    with ThreadPoolExecutor() as pool:
        worker = pool.submit(serve, store, mid, "blue", "green", interval=3,
                             announce=events.put, stop=stop.is_set)
        try:
            initial = events.get(timeout=60)
            url = initial["url"]
            assert urlopen(url+"/one", timeout=15).read() == b"blue"
            assert events.get(timeout=30)["phase"] == "candidate"
            assert urlopen(url+"/one", timeout=15).read() == b"green"
            with pytest.raises(HTTPError) as failure:
                urlopen(url+"/fault", timeout=15)
            assert failure.value.code == 503
            assert events.get(timeout=30)["phase"] == "rollback"
            assert urlopen(url+"/one", timeout=15).read() == b"blue"
        finally:
            stop.set()
            worker.result(timeout=60)
