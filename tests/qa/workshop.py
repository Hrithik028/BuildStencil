"""Independent exhaustive oracle for generated workshop releases, no model calls."""
import argparse
from itertools import combinations
import json
from pathlib import Path
from random import Random

from buildstencil.projects import load_project
from buildstencil.releases import sha
from buildstencil.containers import verify_http_project


def optimum(talks):
    feasible = []
    for size in range(1,len(talks)+1):
        for items in combinations(sorted(talks,key=lambda t:t[1]),size):
            if all(prev[2]<=nxt[1] for prev,nxt in zip(items,items[1:])):
                feasible.append((-sum(t[3] for t in items)," ".join(t[0] for t in items)))
    return min(feasible)[1]


def cases(seed):
    rng = Random(seed)
    for i in range(36):
        n = 2+i%8
        talks=[]
        for name in rng.sample("ABCDEFGHIJKLMNOPQRSTUVWXYZ",n):
            start=rng.randrange(0,13)*10
            talks.append((name,start,start+rng.randint(1,6)*10,rng.randint(1,6)))
        text="\n".join(" ".join(map(str,t)) for t in talks)
        yield text, optimum(talks)
    for bad in ("A 1 1 2","A 1 3 0","A 1 3 4\nA 3 5 8","B 0 1441 1","   ","C 2 6"):
        yield bad,None


def run(folder,seed):
    checks=[]
    for n,(value,expected) in enumerate(cases(seed)):
        checks.append(dict(id=f"probe-{n}",method="POST",path="/solve",status=200 if expected else 400,
                           body_json=json.dumps({"input":value}),json_nonempty=[],body_contains=[],
                           json_equals=json.dumps({"result":expected}) if expected else ""))
    report = {"source":"synthetic","seed":seed,"valid":36,"invalid":6,"releases":{}}
    for archive in sorted(folder.glob("*.zip")):
        raw=archive.read_bytes()
        assert sha(raw)==json.loads(archive.with_suffix(".json").read_text(encoding="utf8"))["digest"]
        result=verify_http_project(load_project(raw)[0],checks)
        assert len(result)==len(checks)+1 and result[0]["passed"]
        failures=[r["id"] for r in result[1:] if not r["passed"]]
        report["releases"][archive.stem]={"passed":len(checks)-len(failures),"failed":failures,
                                         "digest":sha(raw)}
    assert report["releases"]
    print(json.dumps(report,indent=2))
    (folder/f"challenge-{seed}.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    return all(not r["failed"] for r in report["releases"].values())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--seed",type=int,default=639202)
    options=parser.parse_args()
    raise SystemExit(0 if run(options.folder,options.seed) else 1)
