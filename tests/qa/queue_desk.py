"""Exercise clean check-in services with a simultaneous last-seat race, then a phone browser."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from buildstencil.browser import chrome_path, proxy
from buildstencil.containers import docker, verify_http_project, RUN_OPTIONS, PYTHON_IMAGE
from buildstencil.projects import load_project
from buildstencil.releases import sha

RACE = """
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from threading import Barrier

def request(code):
    client = HTTPConnection("127.0.0.1",8000,timeout=6)
    if code is None:
        client.request("GET", "/queue")
    else:
        client.request("POST", "/join",json.dumps({"code":code}),{"Content-Type":"application/json"})
    response=client.getresponse()
    body = response.read(16384)
    return response.status, json.loads(body) if response.status in (200,201) else None

assert request(None)==(200,{"seated":[],"waiting":[]})
assert request("eve")[0]==201
def batch(codes):
    gate=Barrier(len(codes))
    def join(code):
        gate.wait(5)
        return request(code)
    with ThreadPoolExecutor(max_workers=len(codes)) as pool:
        return list(pool.map(join,codes))

rush=batch(["AU","Bo","cam","DE"])
assert sorted(x[1]["status"] for x in rush)==["seated","waiting","waiting","waiting"]
duplicates=batch([" sid ","Sid","SID","sid"])
assert sorted(x[0] for x in duplicates)==[201,409,409,409]
assert [request(x)[0] for x in ["", " A  B", "QUARTZITE","99","abc-d"]]==[400]*5
for code in ["WES","FOX"]:
    assert request(code)[0]==201
status,roster=request(None)
seats,waiting=roster["seated"],roster["waiting"]
assert len(seats)==2 and seats[0]=="EVE" and len(waiting)==6
assert waiting[-3:]==["SID","WES","FOX"]
assert sorted(seats+waiting)==sorted(["EVE","AU","BO","CAM","DE","SID","WES","FOX"])
print(json.dumps(dict(last_seat_allocations=1,duplicate_conflicts=3,invalid_rejections=5,
                      queue_order=True,started_empty=True)))
"""


def run(folder, version):
    archive = (folder / (version + ".zip")).read_bytes()
    evidence = json.loads((folder / (version + ".json")).read_text(encoding="utf8"))
    if evidence["digest"] != sha(archive):
        raise ValueError("Mismatched release")
    files, _ = load_project(archive)
    results = {"version": version, "digest": sha(archive), "source": "synthetic"}

    def exercise(container):
        race = docker("run", *RUN_OPTIONS, "--interactive", "--network", "container:" + container,
                      PYTHON_IMAGE, "python", "-I", "-c", RACE, timeout=35)
        if race.returncode:
            raise RuntimeError(race.stderr[-500:])
        results.update(json.loads(race.stdout))
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=chrome_path(), headless=True)
            try:
                for width, code in ((390, "PAT"), (1280, "SOL")):
                    context = browser.new_context(viewport={"width":width,"height":870},
                                                  service_workers="block", accept_downloads=False)
                    context.route("**/*", lambda route: proxy(container, route))
                    context.route_web_socket("**/*", lambda ws: ws.close())
                    page = context.new_page()
                    page.goto("http://preview.invalid/")
                    page.locator("#code").fill(code)
                    page.locator("#join").click()
                    expect(page.locator("#receipt")).to_contain_text("waiting", timeout=10000)
                    expect(page.locator("#receipt")).to_contain_text(code, timeout=10000)
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    page.screenshot(path=str(folder / f"{version}-{width}.png"),full_page=True)
                    context.close()
                results["widths"] = [390,1280]
            finally:
                browser.close()
    checks = verify_http_project(files, [], browser=exercise)
    assert checks[0]["passed"] and "widths" in results
    (folder / f"{version}-race.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    print(results, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("versions", nargs="+")
    args = parser.parse_args()
    for version in args.versions:
        run(args.folder, version)
