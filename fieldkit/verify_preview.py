"""Check a returned BuildStencil technical preview without extracting or executing it."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import re
from zipfile import ZipFile


def verify(archive):
    with ZipFile(archive) as z:
        names = z.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Duplicate ZIP member")
        if sum(m.file_size for m in z.infolist()) > 200*1024*1024:
            raise ValueError("Unexpected archive size")
        manifest = {}
        for line in z.read("SHA256SUMS.txt").decode().splitlines():
            checksum, name = line.split("  ", 1)
            if (not re.fullmatch("[0-9a-f]{64}", checksum) or name in manifest or
                    name.startswith("/") or ".." in name.split("/") or ":" in name or chr(92) in name):
                raise ValueError("Invalid digest manifest")
            manifest[name] = checksum
        if set(names) != set(manifest) | {"SHA256SUMS.txt"}:
            raise ValueError("Manifest does not match archive")
        for name, checksum in manifest.items():
            if sha256(z.read(name)).hexdigest() != checksum:
                raise ValueError(f"Changed contents of {name}")
        for required in ("mission_store","scheduler","coordinator","research","trials","worktrees","mission_report"):
            if f"buildstencil/{required}.py" not in manifest:
                raise ValueError(f"Missing module {required}")
        count=0
        for domain, folder, expected in (("study","pilot",{"V1","B1","V2"}),
                                          ("cook","pilot",{"S1","T1"}),
                                          ("reading","live-smoke",{"A-4","B-4"})):
            report=json.loads(z.read(f"artifacts/qa/{domain}-report.json"))
            if report["recommendation"] is not None:
                raise ValueError("Unexpected promotion")
            versions = report["releases"]
            if len(versions)!=len(expected) or {a["version"] for a in versions} != expected:
                raise ValueError("Unexpected release list")
            for item in versions:
                path=f"artifacts/{folder}/{item['version']}.zip"
                if item["status"] != "verified" or manifest[path] != item["digest"]:
                    raise ValueError(f"Mismatch for {path}")
                count+=1
        return {"files":len(names),"releases":count,"sha256":sha256(Path(archive).read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    print(json.dumps(verify(parser.parse_args().archive),indent=2))
