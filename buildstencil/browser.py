"""Drive a clean browser through an allowlisted proxy to a network-isolated app."""
import base64
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from buildstencil.containers import ContainerError, docker, RUN_OPTIONS, PYTHON_IMAGE

_ORIGIN = "http://preview.invalid"
_PROXY = """
import base64, http.client, json, sys
request = json.load(sys.stdin)
conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=3)
conn.request(request['method'], request['path'], base64.b64decode(request['body']),
             {"Content-Type":"application/json"})
response = conn.getresponse()
data = response.read(200001)
if len(data)>200000: raise ValueError()
print(json.dumps([response.status,response.getheader("Content-Type","text/plain"),
                  base64.b64encode(data).decode()]))
"""


def chrome_path():
    for path in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                 r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if Path(path).is_file():
            return path
    return shutil.which("chromium") or shutil.which("google-chrome")


def proxy(container, route):
    request = route.request
    url = urlsplit(request.url)
    body = request.post_data_buffer or b""
    if (not request.url.startswith(_ORIGIN + "/") or request.method not in ("GET", "POST")
            or not re.fullmatch(r"/[a-zA-Z0-9_./-]*", url.path)
            or url.query or len(body) > 16384):
        route.abort()
        return
    reply = docker("run", *RUN_OPTIONS, "--interactive", "--network", f"container:{container}",
                   PYTHON_IMAGE, "python", "-I", "-c", _PROXY, timeout=10,
                   input_text=json.dumps({"method": request.method, "path": url.path,
                                          "body": base64.b64encode(body).decode()}))
    if reply.returncode:
        raise ContainerError("Browser proxy failed")
    status, mime, encoded = json.loads(reply.stdout)
    route.fulfill(status=status, body=base64.b64decode(encoded), content_type=mime,
                  headers={"Content-Security-Policy": "default-src 'self' 'unsafe-inline'; "
                           "frame-src 'none'; object-src 'none'; worker-src 'none'"})


def exercise(page, actions):
    """Only trusted test actions on named controls are accepted. No evaluated scripts."""
    from playwright.sync_api import expect
    observations = []
    for step in actions:
        op, target, *args = step
        if not re.fullmatch("[a-z][a-z0-9_-]*", target):
            raise ValueError("Expected an element ID")
        locator = page.locator("#" + target)
        if op == "fill":
            locator.fill(args[0])
        elif op == "click":
            locator.click()
        elif op == "expect":
            locator.wait_for(state="visible")
            field = page.locator(f"textarea#{target},input#{target}").count()
            if not args or any(not s.strip() for s in args):
                raise ValueError("Expected non-empty text")
            try:
                for fragment in args:
                    pattern = re.compile(r"\s+".join(re.escape(word) for word in fragment.split()))
                    if field:
                        expect(locator).to_have_value(pattern, timeout=10000)
                    else:
                        expect(locator).to_contain_text(pattern, use_inner_text=True, timeout=10000)
            except AssertionError as exc:
                raise ContainerError(f"Browser assertion failed on {target}") from exc
            value = locator.input_value() if field else locator.inner_text()
            actual = " ".join(value.split())
            observations.append(actual[:1024])
        else:
            raise ValueError("Unsupported browser action")
    if not observations:
        raise ValueError("A journey must assert a visible outcome")
    return observations


def run_journey(container, actions, *, screenshot=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=chrome_path(), headless=True)
        try:
            context = browser.new_context(service_workers="block", accept_downloads=False)
            context.set_default_timeout(12000)
            context.route("**/*", lambda route: proxy(container, route))
            context.route_web_socket("**/*", lambda ws: ws.close())
            page = context.new_page()
            page.goto(_ORIGIN + "/")
            try:
                return exercise(page, actions)
            except Exception:
                if screenshot:
                    page.screenshot(path=str(screenshot), mask=[page.locator("input, textarea, #result")])
                raise
        finally:
            browser.close()
