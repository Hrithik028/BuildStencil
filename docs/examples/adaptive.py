"""Run a synthetic workshop mission. Each --live run can use the specified model budget."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from buildstencil.coordinator import Coordinator
from buildstencil.mission_store import MissionStore
from buildstencil.scheduler import Scheduler
from buildstencil.mission_report import mission_report
from buildstencil.missions import intake
from buildstencil.strategy import select_strategy


def run(path, live):
    request = json.loads(path.read_text(encoding="utf8"))
    from buildstencil.studio import strategy_for
    select = strategy_for if request.get("profile") == "studio" else select_strategy
    print(json.dumps(select(intake(request)),indent=2),flush=True)
    if not live:
        return
    folder = Path("artifacts/adaptive") / uuid4().hex[:12]
    store = MissionStore(folder/"missions.db")
    mission = store.create(dict(request,request_id="create"))
    mid = mission["id"]
    print("Mission",mid,"in",folder,flush=True)
    scheduler = Scheduler(store, lease_seconds=1200 if request.get("profile") == "studio" else 600)
    scheduler.action(mid,{"action":"schedule","request_id":"go","expected_revision":1})
    try:
        result = scheduler.tick(Coordinator(store))
    finally:
        scheduler.close()
    print(result["status"],result["next_action"],result.get("error",""),flush=True)
    report = mission_report(store, mid)
    (folder/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    from buildstencil.releases import Releases
    for release in report["releases"]:
        version = release["version"]
        archive, evidence = Releases(store).get(mid,version)
        (folder/(version+".zip")).write_bytes(archive)
        (folder/(version+".json")).write_text(json.dumps(evidence,indent=2),encoding="utf8")
        print(version,release["status"],flush=True)
    print(report["costs"])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--input",type=Path,default=Path(__file__).with_name("workshop.json"))
    args = parser.parse_args()
    run(args.input,args.live)
