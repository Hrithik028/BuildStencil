import json
from pathlib import Path

from buildstencil.missions import intake
from buildstencil.projects import validate_checks
from docs.examples import paired


def test_room_checks_are_unseen_and_budgeted():
    request = json.loads(Path("docs/examples/room.json").read_text(encoding="utf8"))
    public = {row["input"] for row in request["examples"]}
    assert intake(request)["limits"]["max_agent_calls"] == 14
    suite = json.loads(Path("tests/qa/room.json").read_text(encoding="utf8"))
    checks = validate_checks(suite["room"]["checks"])
    inputs = {json.loads(check["body_json"])["input"] for check in checks}
    assert len(inputs) == 8 and inputs.isdisjoint(public)


def test_room_history_only_reaches_aided_arm(monkeypatch, tmp_path):
    received = []
    def tick(runner, coordinator):
        lease = runner.claim()
        received.append(lease.brief)
        return runner.finish(lease, dict(progress=True, waiting=True, next_action="fixture"))

    def score(root, cases):
        assert root == tmp_path / "pair"
        assert set(cases) == {"room"}
        for path in cases["room"]["releases"].values():
            assert (root / path).with_name("report.json").exists()
        return dict(paired={})

    monkeypatch.setattr(paired.Scheduler, "tick", tick)
    monkeypatch.setattr(paired, "replay_release", lambda *_: None)
    monkeypatch.setattr(paired, "evaluate", score)
    monkeypatch.setattr(paired.SystemRandom, "shuffle", lambda self, order: order.reverse())
    paired.run(tmp_path / "pair", "room")
    assert received[0].pop("learn_from") == []
    assert len(received[1].pop("learn_from")) == 1
    assert received[0] == received[1]
