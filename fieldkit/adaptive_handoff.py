"""Package the reviewed adaptive preview or verify it without executing any apps."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fieldkit.verify_preview import verify

BASE = Path("artifacts/BuildStencil-integrated-preview.zip")
PREVIEW = Path("artifacts/BuildStencil-adaptive-preview.zip")
ORIGINAL = "93e8c874d84459545555a2f43af8bbaf10a2544f6e14f801f06ca7248967a05b"
RUN = "artifacts/adaptive/629370d4d78d"
VERSIONS = ("A-2", "B-2")
EXTRA = (
    "buildstencil/adaptive.py", "buildstencil/deployments.py", "buildstencil/experiments.py",
    "buildstencil/runtimes.py", "buildstencil/strategy.py", "tests/test_adaptive.py",
    "tests/test_deployments.py", "tests/test_runtimes.py", "tests/test_strategy.py",
    "tests/qa/workshop.py", "tests/qa/workshop_browser.py", "docs/adaptive-results.md",
    "docs/deployments.md", "docs/strategy.md", "docs/examples/adaptive.py",
    "docs/examples/workshop.json", "fieldkit/adaptive_handoff.py",
    "artifacts/qa/shift-handover.md", f"{RUN}/report.json", f"{RUN}/challenge-639202.json",
    *(f"artifacts/qa/runtimes/{rt}.{ext}" for rt in ("node", "flask") for ext in ("zip", "json")),
    *(f"{RUN}/{v}{suffix}" for v in VERSIONS
      for suffix in (".json", ".zip", "-desktop.png", "-phone.png", "-monitor.json")),
)


def inspect_archive(path):
    summary = verify(path)
    with ZipFile(path) as z:
        if z.testzip() or not set(EXTRA).issubset(z.namelist()):
            raise ValueError("Missing or corrupted preview contents")

        def read(name):
            return json.loads(z.read(name + ".json"))

        def binding(name, runtime):
            digest = sha256(z.read(name + ".zip")).hexdigest()
            evidence = read(name)
            if (digest != evidence["digest"] or evidence["runtime"] != runtime
                    or evidence["review"]["approved"] is not True):
                raise ValueError(f"Invalid release evidence for {name}")
            return digest

        for runtime in ("node", "flask"):
            binding(f"artifacts/qa/runtimes/{runtime}", runtime)
        report = read(f"{RUN}/report")
        challenge = read(f"{RUN}/challenge-639202")
        if (report["recommendation"] is not None or challenge["source"] != "synthetic"
                or sorted(r["version"] for r in report["releases"]) != list(VERSIONS)):
            raise ValueError("Unexpected workshop report")
        for release in report["releases"]:
            version = release["version"]
            name = f"{RUN}/{version}"
            digest = binding(name, "node")
            monitor = read(name + "-monitor")
            cases = challenge["releases"][version]
            if (release["status"] != "verified" or release["digest"] != digest
                    or cases["digest"] != digest or cases["passed"] != 42 or cases["failed"]
                    or monitor["digest"] != digest or monitor["source"] != "synthetic"
                    or monitor["events"][-1]["state"] != "stopped"
                    or not any(e["reason"] == "health_passed" for e in monitor["events"])):
                raise ValueError(f"Mismatched workshop results for {version}")
            summary["releases"] += 1
        summary["runtime_fixtures"] = 2
    return summary


def package():
    if verify(BASE)["sha256"] != ORIGINAL:
        raise ValueError("Expected the reviewed M7 archive")
    with ZipFile(BASE) as z:
        data = {name: z.read(name) if name.startswith("artifacts/") else Path(name).read_bytes()
                for name in z.namelist() if name != "SHA256SUMS.txt"}
    data.update({name: Path(name).read_bytes() for name in EXTRA})
    manifest = "".join(f"{sha256(body).hexdigest()}  {name}\n" for name, body in sorted(data.items()))
    with ZipFile(PREVIEW, "x", ZIP_DEFLATED) as z:
        for name, body in sorted(data.items()):
            z.writestr(name, body)
        z.writestr("SHA256SUMS.txt", manifest)
    return inspect_archive(PREVIEW)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, help="Only inspect the specified adaptive archive")
    options = parser.parse_args()
    print(json.dumps(inspect_archive(options.verify) if options.verify else package(), indent=2))
