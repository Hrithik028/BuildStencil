import argparse
import io
import json
import sys
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from buildstencil.projects import replay_project
from buildstencil.releases import replay_release
from buildstencil.containers import ContainerError
from buildstencil.workflow import MAX_ARTIFACT_BYTES, ReplayError, replay_artifact


def main() -> int:
    parser = argparse.ArgumentParser(description="Recheck a saved BuildStencil artifact.")
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--evidence", type=Path, help="Also repeat the trusted browser journey")
    args = parser.parse_args()
    try:
        with args.artifact.open("rb") as archive:
            data = archive.read(MAX_ARTIFACT_BYTES + 1)
        if len(data) > MAX_ARTIFACT_BYTES:
            raise ReplayError("Artifact exceeds the replay size limit")
        with ZipFile(io.BytesIO(data)) as index:
            project = "project.json" in index.namelist()
        if args.evidence:
            evidence = json.loads(args.evidence.read_text(encoding="utf8"))
            checks = replay_release(data, evidence)
        else:
            checks = replay_project(data) if project else replay_artifact(data).checks
    except (BadZipFile, OSError, ValueError, KeyError, TypeError, ContainerError, ReplayError) as error:
        print(f"Replay failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "verified", "checks": checks}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
