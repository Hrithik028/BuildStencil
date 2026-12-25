from hashlib import sha256
from types import SimpleNamespace

import pytest

from buildstencil import conformance, device_acceptance, containers


@pytest.mark.parametrize("runtime", ["python", "node"])
def test_adapter_replay_and_digest_change(monkeypatch, runtime):
    monkeypatch.setattr(conformance, "_local_engine", lambda: None)
    monkeypatch.setattr(conformance, "ensure_runtime", lambda _: None)
    monkeypatch.setattr(conformance, "image_id", lambda name: name)
    calls = []

    def verify(files, checks):
        calls.append(files)
        return [dict(id=name, status=200, passed=True) for name in ["startup", "identity", "sandbox"]]

    monkeypatch.setattr(conformance, "verify_http_project", verify)
    assert conformance.qualify(runtime)["verdict"] == "fixture_passed"
    assert len(calls) == 2 and calls[0] == calls[1] and calls[0] is not calls[1]
    monkeypatch.setattr(conformance, "image_id", lambda _: str(len(calls)))
    with pytest.raises(ValueError, match="Unstable"):
        conformance.qualify(runtime)


def test_cleanup_after_cancel(monkeypatch):
    commands = []

    def docker(*args, **kwargs):
        commands.append(args)
        if "--interactive" in args:
            raise KeyboardInterrupt
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(containers, "docker", docker)
    with pytest.raises(KeyboardInterrupt):
        containers.verify_http_project({"app.py": "pass"}, [])
    assert [cmd[0] for cmd in commands[-3:]] == ["rm", "rm", "image"]
    assert "--network=none" in commands[0] and "--network=none" in commands[1]
    assert {"--memory=128m", "--pids-limit=32", "--cpus=1", "--read-only"} <= set(commands[1])


def test_operator_run_verifies_apk_and_holds_distribution(tmp_path, monkeypatch):
    apk = tmp_path / "preview.apk"
    source = tmp_path / "source.zip"
    apk.write_bytes(b"fixture")
    source.write_bytes(b"source")
    outputs = {"pm": "package:/data/app/~a/b==/base.apk", "sha256sum": sha256(b"fixture").hexdigest(),
               "settings": "1", "ro.build.version.sdk": "35", "ro.product.model": "Pixel",
               "ro.kernel.qemu": "1"}

    def run(cmd, **kwargs):
        assert cmd[:4] == ["adb", "-s", "private_serial", "shell"]
        return SimpleNamespace(stdout=outputs[cmd[5] if cmd[4] == "getprop" else cmd[4]])

    monkeypatch.setattr(device_acceptance.subprocess, "run", run)
    result = device_acceptance.observe("private_serial", source, apk, lambda _: "pass")
    assert result["distribution"] == "hold" and "private_serial" not in str(result)
    assert result["device"]["emulator_hint"]
    outputs["settings"] = "0"
    with pytest.raises(ValueError, match="airplane"):
        device_acceptance.observe("private_serial", source, apk)
    outputs["sha256sum"] = "wrong"
    with pytest.raises(ValueError, match="artifact"):
        device_acceptance.observe("private_serial", source, apk)
