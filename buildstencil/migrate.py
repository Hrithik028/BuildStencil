"""Produce a migrated copy of a stopped BuildStencil Compose app volume."""
import argparse
import json
from pathlib import Path
import re
from uuid import uuid4

from buildstencil._migrate import validate
from buildstencil.containers import docker, RUN_OPTIONS, ContainerError
from buildstencil.deployments import _local_engine
from buildstencil.runtimes import PYTHON_BASE


def checked(*args, **kwargs):
    result = docker(*args, **kwargs)
    if result.returncode:
        raise ContainerError(result.stderr[-400:])
    return result.stdout.strip()


def copy_volume(source, plan):
    validate(plan)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,90}_data_[a-f0-9]{16}|stencil-copy-[a-f0-9]{32}", source):
        raise ValueError("Use a BuildStencil SQLite volume")
    _local_engine()
    info = json.loads(checked("volume", "inspect", source))[0]
    if info["Driver"] != "local" or info.get("Options"):
        raise ValueError("Use an ordinary local volume")
    if checked("ps", "-q", "--filter", "volume=" + source):
        raise ValueError("Stop the source application first")
    setup = f"FROM {PYTHON_BASE}\nRUN mkdir /data && chown 65534:65534 /data && chmod 700 /data\n"
    image = checked("build", "--network=none", "--pull=false", "-q", "-", input_text=setup, timeout=60)
    target = "stencil-copy-" + uuid4().hex
    checked("volume", "create", "--label", "buildstencil.source=" + source, target)
    try:
        version = checked("run", *RUN_OPTIONS, "--network=none", "--interactive",
                          "--mount", f"type=volume,src={source},dst=/source,readonly,volume-nocopy",
                          "--mount", f"type=volume,src={target},dst=/data",
                          image, "python", "-I", "-c", Path(__file__).with_name("_migrate.py").read_text(),
                          input_text=json.dumps(plan), timeout=60)
        if version != str(plan["from_version"] + 1):
            raise ValueError("Unexpected schema version")
    except Exception as exc:
        raise ContainerError(f"Migration failed. Do not attach incomplete volume {target}") from exc
    return dict(source=source, target=target, version=int(version))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volume")
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    print(json.dumps(copy_volume(args.volume, json.loads(args.plan.read_text(encoding="utf8")))))
