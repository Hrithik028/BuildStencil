"""Freeze a supervised comparison or launch one assigned, reviewed local preview."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re

from buildstencil.releases import sha
from fieldkit.comparison import VERSIONS, preview, read_release
from fieldkit.fieldkit import INSTRUCTIONS, collect, field
from fieldkit.observer import _check, _identifier, _preflight, _read, _request, tasks_digest


def register(api, tasks, roster, protocol, revision):
    _check(_identifier(protocol) and type(revision) is int and revision > 0, "Invalid protocol or revision")
    _check(len(roster) == 15 and all(_identifier(p) for p in roster) and len(set(roster)) == 15,
           "Requires 15 different assigned pseudonyms")
    policy = dict(protocol_id=protocol, source="observed", control="manual", methods=VERSIONS,
                  answers=tasks["answers"], required_successes=4, seconds_per_success=60, minimum_gain=1)
    receipt = api("/experiments", dict(request_id="freeze-"+protocol, expected_revision=revision,
                  policy=policy, tasks_digest=tasks_digest(tasks), control_instructions=INSTRUCTIONS))
    lock = api("/experiments/"+protocol+"/lock", dict(request_id="lock-"+protocol,
               expected_revision=receipt["revision"], participants=roster))
    return {key:tasks[key] for key in ("cases","answers","control_instructions")} | lock | {"protocol_id":protocol}


def check_slot(api, mid, manifest, participant):
    _check(_identifier(participant) and participant in manifest["allocation"], "Unknown participant")
    _check(_identifier(manifest["protocol_id"]) and manifest["source"] == "observed", "Wrong protocol")
    state = api("")
    _check(state["status"] in ("active","waiting_for_input"), "Mission is closed")
    _, _, prior = _preflight(api, mid, manifest, {"participant_ref":participant}, None)
    _check(prior is None, "This slot has already been recorded")
    return manifest["allocation"][participant]["method"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mission",required=True)
    cli.add_argument("--port",type=int,default=8000)
    cli.add_argument("--output",type=Path,required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tasks",type=Path)
    mode.add_argument("--manifest",type=Path)
    cli.add_argument("--roster",type=Path)
    cli.add_argument("--revision",type=int)
    cli.add_argument("--protocol")
    cli.add_argument("--participant")
    args = cli.parse_args()
    token = os.environ.get("BUILDSTENCIL_TOKEN","")
    if (not re.fullmatch("[a-f0-9]{32}",args.mission) or not 0 < args.port < 65536
            or not token or args.output.exists() or not args.output.parent.is_dir()):
        cli.error("Check mission, service credentials, port and unused private output path")

    def api(path, payload=None):
        return _request(args.port, token, "/missions/"+args.mission+path,payload)

    if args.tasks:
        if not args.roster or not args.protocol or not args.revision:
            cli.error("Supply --roster, --protocol and --revision")
        roster = args.roster.read_text(encoding="utf-8-sig").splitlines()
        if input("Confirm approved enrollment and independently checked tasks [type freeze] ") != "freeze":
            return
        manifest = register(api,_read(args.tasks),roster,args.protocol,args.revision)
        with args.output.open("x",encoding="utf8") as f:
            json.dump(manifest,f,indent=2)
        return

    manifest = _read(args.manifest)
    arm = check_slot(api,args.mission,manifest,args.participant)
    with ExitStack() as stack:
        archive, origin = None, ""
        if arm != "manual":
            folder = Path("artifacts/pilot")
            raw, _ = read_release(folder,VERSIONS[arm])
            _check(sha(raw)==manifest["bindings"][arm],"Locked build differs from local copy")
            archive = folder/(VERSIONS[arm]+".zip")
            origin = stack.enter_context(preview(raw))
        session = field(manifest,args.participant,origin,archive)
        if input("Confirm consent, assignment and readiness [type verified] ") != "verified":
            return
        check_slot(api,args.mission,manifest,args.participant)
        collect(session,args.output)


if __name__ == "__main__":
    main()
