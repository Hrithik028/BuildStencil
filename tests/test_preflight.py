import json
from pathlib import Path
from types import SimpleNamespace

from buildstencil.missions import intake
from buildstencil import preflight


def brief():
    return intake(json.loads(Path("docs/examples/lift.json").read_text()))


def test_preflight_reports_platform_budget_and_capacity(monkeypatch, tmp_path):
    monkeypatch.setattr(preflight.shutil, "disk_usage", lambda _: SimpleNamespace(free=8_000_000))
    monkeypatch.setattr(preflight.shutil, "which", lambda name: "tool")
    monkeypatch.setattr(preflight, "ensure_runtime", lambda name: None)
    plan = preflight.inspect(brief(), tmp_path)
    assert plan["ready"] and plan["required_calls"] <= plan["remaining_calls"]
    blocked = preflight.inspect(brief(), tmp_path, remaining=2, disk=1, seconds=0)
    assert set(blocked["blocked"]) == {"deadline", "call_budget", "disk_budget"}
    assert not blocked["ready"]


def test_preflight_does_not_claim_capacity_without_engine_or_agent(monkeypatch, tmp_path):
    monkeypatch.setattr(preflight.shutil, "disk_usage", lambda _: SimpleNamespace(free=9_000_000))
    monkeypatch.setattr(preflight.shutil, "which", lambda name: None if name == "codex" else "git")
    monkeypatch.setattr(preflight, "ensure_runtime", lambda name: None)
    assert preflight.inspect(brief(), tmp_path)["blocked"] == ["agent_runtime"]


def test_offline_public_research_is_a_preflight_block(monkeypatch, tmp_path):
    data = json.loads(Path("docs/examples/lift.json").read_text())
    data.update(research_mode="provided_and_public", public_query="lift safety")
    data.pop("profile")
    data["profile"] = "studio"
    body = intake(data)
    monkeypatch.setattr(preflight.shutil, "disk_usage", lambda _: SimpleNamespace(free=9_000_000))
    monkeypatch.setattr(preflight.shutil, "which", lambda name: "tool")
    monkeypatch.setattr(preflight, "ensure_runtime", lambda name: None)
    result = preflight.inspect(body, tmp_path, offline=True)
    assert "offline_research" in result["blocked"]
