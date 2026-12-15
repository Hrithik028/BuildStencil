"""Exercise actual study releases in a fresh synthetic mission, then replay the result."""
import argparse
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen
from uuid import uuid4

from playwright.sync_api import sync_playwright

from buildstencil.containers import DOCKERFILE, RUN_OPTIONS, docker, ensure_runtime
from buildstencil.mission_store import MissionStore
from buildstencil.pilots import source
from buildstencil.projects import load_project
from buildstencil.releases import Releases, sha
from buildstencil.trials import TrialStore
from fieldkit.browser_evaluation import DEVICES, browser_executable, interact, new_page, require, withdraw
from fieldkit.fieldkit import INSTRUCTIONS, METHODS, TYPES, Session, cases, key, serve

VERSIONS = {"manual": "chat-v1", "A": "V1", "B": "B1"}


def read_release(folder, version):
    raw = (folder / (version+".zip")).read_bytes()
    evidence = json.loads((folder / (version+".json")).read_text(encoding="utf8"))
    if (version not in ("V1", "B1") or sha(raw) != evidence["digest"]
            or not evidence["review"]["approved"] or not evidence["observations"]
            or load_project(raw)[0] != source(version)):
        raise ValueError("Requires an unchanged, reviewed study template")
    return raw, evidence


@contextmanager
def preview(raw):
    """Only used with the locally reviewed study templates, on a random loopback port."""
    name = "stencil-field-" + uuid4().hex
    files, _ = load_project(raw)
    if files not in [source("V1"), source("B1")]:
        raise ValueError("Unsupported preview")
    with TemporaryDirectory(prefix="field-preview-") as tmp:
        root = Path(tmp)
        (root/"project").mkdir()
        (root/"Dockerfile").write_bytes(DOCKERFILE.encode())
        for filename, text in files.items():
            (root/"project"/filename).write_bytes(text.encode())
        try:
            docker("build", "--network=none", "--pull=false", "-t", name, tmp, timeout=90).check_returncode()
            docker("run", *RUN_OPTIONS, "--detach", "--name", name, "-p",
                   "127.0.0.1::8000", name).check_returncode()
            port = int(docker("port", name, "8000/tcp").stdout.strip().split(":")[-1])
            origin = f"http://127.0.0.1:{port}"
            for _ in range(40):
                try:
                    with urlopen(origin, timeout=2) as response:
                        if response.read() != files["index.html"].encode():
                            raise ValueError("Served UI differs from verified archive")
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError("Preview unavailable")
            yield origin
        finally:
            docker("rm", "--force", name)
            docker("image", "rm", name)


def compare_device(browser, db, packages, previews, device, seed):
    store = MissionStore(db)
    versions = Releases(store)
    trials = TrialStore(store, Releases.digest)
    mission = store.create({"request_id":"begin", "problem":"Compare study methods in synthetic sessions"})
    mid = mission["id"]
    for method, package in packages.items():
        versions.save(mid, VERSIONS[method], package, revision=mission["revision"])
    samples = cases(seed)
    protocol = "synthetic-" + device
    policy = {"protocol_id":protocol, "source":"synthetic", "control":"manual", "methods":VERSIONS,
              "answers":{k:key(rows) for k,rows in samples.items()}, "required_successes":4,
              "seconds_per_success":60, "minimum_gain":1}
    frozen = trials.freeze(mid, {"request_id":"freeze", "expected_revision":mission["revision"],
                                 "control_instructions":INSTRUCTIONS, "policy":policy})
    locked = trials.lock(mid, protocol, {"request_id":"lock", "expected_revision":frozen["revision"],
                         "participants":[f"agent-{i:02}" for i in range(len(METHODS)*len(samples))]})
    rev = locked["revision"]
    phone = device == "phone"
    for ref, slot in sorted(locked["allocation"].items()):
        method, case = slot["method"], slot["case_id"]
        require(method=="manual" or sha(packages[method][0])==locked["bindings"][method], "binding")
        session = Session(samples[case],method,previews.get(method,""))
        with browser.new_context(**DEVICES[device],service_workers="block",accept_downloads=False) as ctx:
            with serve(session) as (url,_):
                page = new_page(ctx,url)
                page.set_default_timeout(10000)
                observation = interact(page,session,method,phone,TYPES.index(case))
                require(observation["rows"]==samples[case], "different_inputs")
        record = dict(session.record)
        record.pop("ended_at")
        record.update(protocol_id=protocol, trial_id=ref, participant_ref=ref, case_id=case,
                      artifact_ref=locked["bindings"][method], assisted=False, violation=False,
                      observed_at=None)
        receipt = trials.record(mid,protocol,{"request_id":ref,"expected_revision":rev,"trial":record})
        require(receipt["recommendation"] is None, "simulation_promoted")
        rev = receipt["revision"]
    result = TrialStore(MissionStore(db),Releases.digest).results(mid,protocol)
    require(result==receipt["result"], "replay_changed")
    require(result["winner"] is None and result["promotion"] is None and result["decision"]=="retain",
            "expected_no_qualifying_gain")
    for method in METHODS:
        require(result["scores"][method]["successes"]==5,"unexpected_score")
        with browser.new_context(**DEVICES[device],service_workers="block",accept_downloads=False) as ctx:
            with serve(Session(samples["single"],method,previews.get(method,""))) as (url,session):
                withdraw(new_page(ctx,url),session,phone)
    return {"decision":result["decision"], "reason":result["reason"], "scores":result["scores"],
            "replayed":True, "withdrawals_checked":3, "promotion":result["promotion"]}


def run(root, seed):
    ensure_runtime()
    packages = {m:read_release(root/"pilot",VERSIONS[m]) for m in ("A","B")}
    report = {"source":"synthetic","participants":0,"seed":seed,
              "note":"Browser automation timings include input and transport. Human benefit is unknown.",
              "artifacts":{VERSIONS[m]:sha(p[0]) for m,p in packages.items()}, "devices":{}}
    with TemporaryDirectory() as tmp, ExitStack() as stack, sync_playwright() as driver:
        urls = {m:stack.enter_context(preview(p[0])) for m,p in packages.items()}
        browser = driver.chromium.launch(executable_path=browser_executable(),headless=True)
        report["browser"] = browser.version
        try:
            for device in DEVICES:
                report["devices"][device] = compare_device(
                    browser,Path(tmp)/(device+".sqlite"),packages,urls,device,seed)
                print(device, "passed", flush=True)
        finally:
            browser.close()
    (root/"qa").mkdir(exist_ok=True)
    (root/"qa"/"field-comparison.json").write_text(json.dumps(report,indent=2),encoding="utf8")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,default=872318)
    run(Path("artifacts"),parser.parse_args().seed)
