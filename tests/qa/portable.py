"""Copy the runtime and reviewed releases to a clean directory, then replay each."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def run(root=Path("artifacts")):
    results = []
    with TemporaryDirectory(prefix="stencil-handoff-") as temp:
        folder = Path(temp)
        (folder / "buildstencil").mkdir()
        for path in Path("buildstencil").glob("*.py"):
            shutil.copy(path, folder / "buildstencil")
        for version in ("V1", "B1", "V2", "S1", "T1", "A-4", "B-4"):
            origin = root / ("live-smoke" if "-" in version else "pilot")
            archive = folder / (version + ".zip")
            record = folder / (version + ".json")
            shutil.copy(origin / archive.name, archive)
            shutil.copy(origin / record.name, record)
            evidence = json.loads(record.read_text(encoding="utf8"))
            with ZipFile(archive) as z:
                assert z.testzip() is None
                assert sorted(z.namelist()) == sorted(["Dockerfile", "project.json", "report.json",
                                                       "project/index.html", "project/app.py", "project/logic.py"])
                assert all(b"BUILDSTENCIL_TOKEN" not in z.read(name) for name in z.namelist())
            proc = subprocess.run(
                [sys.executable, "-m", "buildstencil.replay", archive.name, "--evidence", record.name],
                check=True, timeout=180, cwd=folder, stdout=subprocess.PIPE,
            )
            data = json.loads(proc.stdout)
            assert data["status"] == "verified" and len(data["checks"]) == evidence["check_count"] + 1
            results.append({"version": version, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                            "checks": data["checks"], "visible_results": len(evidence["observations"])})
            print(version, "verified", flush=True)
    (root / "qa").mkdir(exist_ok=True)
    (root / "qa/portable.json").write_text(json.dumps(results, indent=2), encoding="utf8")


if __name__ == "__main__":
    run()
