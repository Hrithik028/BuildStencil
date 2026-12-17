import json
from zipfile import ZipFile

import pytest

from buildstencil import canary


def test_remote_preview_and_unapproved_context_refused(monkeypatch):
    monkeypatch.setattr(canary, "_local_engine", lambda: None)
    monkeypatch.setattr(canary, "checked", lambda *a: "tcp://remote")
    with pytest.raises(ValueError, match="observed"):
        canary.run(None, "m", "V1", context="remote", preview=True)
    with pytest.raises(ValueError, match="SSH"):
        canary.run(None, "m", "V1", context="remote")


@pytest.mark.parametrize("failure", ["up", "health", "revoked"])
def test_cleanup_even_after_failure(monkeypatch, failure):
    commands = []
    def checked(*args, **kwargs):
        commands.append(args)
        if "up" in args and failure == "up" or "exec" in args and failure == "health":
            raise canary.ContainerError("unhealthy")
        return "a"*64
    def stage(store, mid, version, package, mode):
        config = {"services":{"app":{"image":"stencil:test","healthcheck":{"test":["CMD","check"]}}}}
        with ZipFile(package, "w") as z:
            z.writestr("compose.yaml", json.dumps(config))
        return {"release":"abc"}
    def assessment(_):
        blocked = failure == "revoked" and bool(commands)
        return dict(decision="stop_and_investigate" if blocked else "await_observations",
                    versions=[dict(version="V1",technical=True,digest="abc")])
    monkeypatch.setattr(canary, "checked", checked)
    monkeypatch.setattr(canary, "stage", stage)
    monkeypatch.setattr(canary, "mission_report", lambda *_: {})
    monkeypatch.setattr(canary, "assess", assessment)
    monkeypatch.setattr(canary, "_local_engine", lambda: None)
    with pytest.raises((canary.ContainerError, ValueError)):
        canary.run(None, "m", "V1", preview=True)
    assert "down" in commands[-1]
    assert commands[0][2].startswith("stencil-canary-") and commands[0][2] == commands[-1][2]
