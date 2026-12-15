"""Integration tests with real Git and isolated model/transport doubles."""
import json
import time
import pytest
from buildstencil import adaptive
from buildstencil.agents import AgentError
from buildstencil.coordinator import Coordinator
from buildstencil.experiments import validate_benchmark, latest_output
from buildstencil.mission_report import mission_report
from buildstencil.mission_store import MissionStore
from buildstencil.releases import Releases
from buildstencil.scheduler import Scheduler
from tests.test_mission_continuity import service

CASES=[{"input":"sun","result":"SUN"},{"input":"unseen-slate","result":"UNSEEN-SLATE"}]


@pytest.mark.parametrize("bad", [[], CASES[:1], CASES+CASES, [None,{}], CASES+[{"input":" ", "result":"ok"}]])
def test_invalid_cases(bad):
    with pytest.raises(ValueError):
        validate_benchmark(bad)


def test_process_endpoint_without_build(tmp_path):
    with service(tmp_path/"process.db") as api:
        code,mission=api("/missions",dict(request_id="owner",profile="adaptive",problem="Handoff checklist",
                                          evidence=["Lost inventory at handover"],deliverable="process"))
        assert code==201
        path=mission["url"]
        assert api(path+"/deliverable",token="wrong")[0]==401
        assert api(path+"/actions",dict(request_id="go",expected_revision=1,action="schedule"))[0]==200
        until=time.monotonic()+6
        while time.monotonic()<until and api(path+"/deliverable")[0]!=200:
            time.sleep(.1)
        data=api(path+"/deliverable")[1]["deliverable"]
        assert data["checklist"] and "Procedure" in data["markdown"]
        assert api(path+"/strategy")[1]["strategy"]["route"]=="process"
        assert api(path+"/evaluation")[0]==404
        assert api(path+"/report")[1]["costs"]["calls"]==0


def fixture(tmp_path,monkeypatch,interrupted=False,fail=False):
    store=MissionStore(tmp_path/"missions.db")
    mid=store.create(dict(profile="adaptive",problem="Build a web app to capitalize pasted text.",
                          request_id="start",benchmark=CASES,evidence=["A helper needs uppercase labels."]))["id"]
    runner=Scheduler(store)
    runner.action(mid,dict(request_id="go",action="schedule",expected_revision=1))
    monkeypatch.setattr(adaptive,"ensure_runtime",lambda name:None)
    calls=[]
    def agent(role,c):
        nonlocal interrupted
        calls.append(role)
        if role=="scoped_builder":
            assert "unseen-slate" not in json.dumps(c)
            if interrupted and c["candidate"]=="B" and c["task"]=="server":
                interrupted=False
                raise AgentError("scoped_builder agent did not complete")
            return {"files":[{"path":p,"contents": "# "+c["candidate"]+" "+str(len(calls))+"\n"} for p in c["owns"]]}
        if role=="project_reviewer":
            return {"approved":True,"explanation":"Approved by test double"}
        a={"findings":[dict(source_id="supplied-0",quote="helper",interpretation="Need help",
                           stance="supports")],"gap":"Time unknown"}
        if role=="critic":
            a["proceed"]=True
        if role=="researcher":
            a["alternatives"]=[dict(task=c["task"],prediction="Faster",intervention=idea,
                               falsifier="Slower",source_id="supplied-0") for idea in ["Direct","Review"]]
        return a
    def probe(files,checks,journey,**kwargs):
        nonlocal fail
        results=[{"id":i,"passed":True} for i in ["startup",*[c["id"] for c in checks]]]
        if fail:
            fail=False
            results[-1]["passed"]=False
        return results,["test observation"]
    verify=adaptive.verify_candidate
    monkeypatch.setattr(adaptive,"verify_candidate",lambda *a,**kw:verify(*a,probe=probe,**kw))
    return store,mid,runner,Coordinator(store,agent=agent),calls


def test_two_generations_same_benchmark_and_independent_parents(tmp_path,monkeypatch):
    store,mid,runner,coordinator,calls=fixture(tmp_path,monkeypatch)
    original=runner.tick(coordinator)
    first=original["details"]
    assert len(first["evaluation"]["verified"])==2
    assert first["evaluation"]["withheld"]==1
    assert runner.tick(coordinator) is None
    store.record(mid,"feedback",dict(request_id="change",expected_revision=original["revision"],
                                     source="owner",text="Keep the answer visible during corrections."))
    next_run=Scheduler(MissionStore(store.path)).tick(coordinator)["details"]
    assert first["evaluation"]["benchmark_digest"]==next_run["evaluation"]["benchmark_digest"]
    for arm,parent in next_run["parents"].items():
        target=next_run["plan"]["policy"]["methods"][arm]
        assert next_run["builds"][target]["base_commit"]==first["builds"][parent]["commit"]
        assert Releases(store).get(mid,target)[1]["parent_digest"]==first["builds"][parent]["digest"]
    report=mission_report(store,mid)
    assert len(report["releases"])==4 and report["costs"]["calls"]==len(calls)
    assert "unseen-slate" not in json.dumps(report)
    assert latest_output(store,mid,"evaluation")["evaluation"]["promotion"] is None


def test_resume_only_interrupted_task(tmp_path,monkeypatch):
    store,mid,runner,coordinator,calls=fixture(tmp_path,monkeypatch,interrupted=True)
    original=runner.tick(coordinator)
    assert original["details"]["evaluation"]["failed"]==["B-2"]
    runner.action(mid,dict(request_id="retry",action="resume",expected_revision=original["revision"]))
    before=len(calls)
    continued=runner.tick(coordinator)["details"]
    assert continued["resumed"] and continued["evaluation"]["failed"]==[]
    assert calls[before:]==["scoped_builder","project_reviewer"]


def test_bounded_repair_before_release(tmp_path,monkeypatch):
    store,mid,runner,coordinator,calls=fixture(tmp_path,monkeypatch,fail=True)
    result=runner.tick(coordinator)["details"]
    assert result["evaluation"]["failed"]==[]
    assert result["builds"]["A-2"]["previous_attempt"]["status"]=="failed"
    assert calls.count("scoped_builder")==7


def test_scheduler_consumes_only_completed_observed_aggregates(tmp_path):
    from datetime import datetime,timezone
    from buildstencil.trials import TrialStore, sign_observation
    from buildstencil.experiments import experiment_context
    from buildstencil.releases import sha
    store=MissionStore(tmp_path/"study.db")
    mid=store.create(dict(profile="adaptive",problem="Build a web app",request_id="initial"))["id"]
    runner=Scheduler(store)
    runner.action(mid,dict(request_id="go",action="schedule",expected_revision=1))
    releases=Releases(store)
    releases.save(mid,"V1",(b"fixture",{"digest":sha(b"fixture")}),revision=2)
    runner.tick(lambda lease:dict(waiting=True,next_action="observe"))
    trials=TrialStore(store,Releases.digest,{"test":"fixture-key"})
    policy=dict(protocol_id="experiment",source="observed",control="manual",
                methods={"manual":"original","A":"V1"},answers={"case":["ok"]},
                seconds_per_success=60,required_successes=1,minimum_gain=1)
    trials.freeze(mid,dict(request_id="freeze",policy=policy,expected_revision=3,control_instructions="test"))
    lock=trials.lock(mid,"experiment",dict(request_id="lock",expected_revision=4,
                                          participants=["private1","private2"]))
    assert experiment_context(store,mid)[1]["slots_missing"]==2
    for i,(ref,slot) in enumerate(lock["allocation"].items()):
        assert runner.claim() is None
        trial=dict(**slot,trial_id=ref,protocol_id="experiment",source="observed",
                   participant_ref=ref,artifact_ref=lock["bindings"][slot["method"]],answer="ok",
                   elapsed_seconds=10,assisted=False,violation=False,status="answered",
                   observed_at=datetime.now(timezone.utc).isoformat())
        body=dict(request_id=ref,expected_revision=5+i,observer="test",consent_ref="dummy",trial=trial)
        body["signature"]=sign_observation("fixture-key",mid,lock["lock_digest"],body)
        trials.record(mid,"experiment",body)
        assert experiment_context(store,mid)[1]["slots_missing"]==1-i
    lease=runner.claim()
    assert lease and lease.mid==mid
    outcome=experiment_context(store,mid)[1]
    assert outcome["decision"]=="retain" and "private" not in json.dumps(outcome)
    runner.finish(lease,dict(waiting=True,next_action="observed"))
    assert runner.claim() is None
