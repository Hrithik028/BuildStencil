"""Exercise the monitored deployment of a locally generated workshop mission."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Event

from playwright.sync_api import sync_playwright, expect
from buildstencil.browser import chrome_path
from buildstencil.deployments import Deployments
from buildstencil.mission_store import MissionStore


def exercise(folder, version, driver):
    app=Deployments(MissionStore(folder/"missions.db"))
    mid=json.loads((folder/"report.json").read_text(encoding="utf8"))["id"]
    active=[]
    ready=Event()

    def announce(record):
        if record["state"]=="running":
            active.append(record)
            ready.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        job=pool.submit(app.run,mid,version,mode="preview",interval=3,samples=30,announce=announce)
        if not ready.wait(100):
            job.result(timeout=10)
            raise RuntimeError("Gateway unavailable")
        deployment=active[0]["id"]
        try:
            browser=driver.chromium.launch(executable_path=chrome_path(),headless=True)
            for device,width in (("desktop",1320),("phone",390)):
                page=browser.new_page(viewport={"width":width,"height":844})
                page.goto(active[0]["url"])
                rows=page.locator("#rows")
                rows.fill("D 40 60 3\nD 60 80 7")
                page.locator("#submit").click()
                expect(rows).to_have_attribute("aria-invalid","true", timeout=10000)
                invalid=page.request.post(active[0]["url"]+"/solve",data={"input":rows.input_value()})
                assert invalid.status==400
                rows.fill("A 540 600 7\nB 540 570 4\nC 570 600 5\nD 600 660 6\nE 600 660 6")
                page.locator("#submit").click()
                expect(page.locator("#result")).to_have_text("B C D", timeout=10000)
                if version.startswith("B"):
                    summary=page.locator("details:not([open]) summary")
                    if summary.count():
                        summary.first.click()
                    expect(page.locator("body")).to_contain_text("Excluded", ignore_case=True)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                page.screenshot(path=str(folder/f"{version}-{device}.png"), full_page=True)
                page.close()
            browser.close()
        finally:
            app.stop(deployment)
        status=job.result(timeout=25)
    assert status["state"]=="stopped" and status["url"] is None
    events=app.history(deployment)
    return {"version":version,"digest":status["digest"],"viewports":[1320,390],
            "source":"synthetic","duplicate_status":400,"answer":"B C D",
            "events":[{key:e[key] for key in ("state","reason","latency_ms","observed")} for e in events]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("versions",nargs="+")
    args=parser.parse_args()
    with sync_playwright() as driver:
        for version in args.versions:
            summary=exercise(args.folder,version,driver)
            (args.folder/f"{version}-monitor.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
            print(version,"passed",flush=True)

