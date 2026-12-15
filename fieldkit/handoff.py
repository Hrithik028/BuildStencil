"""Rebuild a sanitized handoff from the original verified preview and reviewed additions."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from fieldkit.verify_preview import verify

ORIGINAL = "1244776302d6fb778f3b1c709c087039535fe7d9d8d38e0a5569ee023dc8d1c9"
ADDITIONS = (
    "fieldkit/__init__.py", "fieldkit/README.md", "fieldkit/browser_evaluation.py",
    "fieldkit/comparison.py", "fieldkit/fieldkit.py", "fieldkit/launch.py",
    "fieldkit/observer.py", "fieldkit/overnight.py", "fieldkit/practice.html",
    "fieldkit/study.html", "fieldkit/test_fieldkit.py", "fieldkit/test_overnight.py",
    "fieldkit/test_preview.py", "fieldkit/verify_preview.py", "fieldkit/handoff.py",
    "tests/test_field_observer.py", "artifacts/qa/field-comparison.json",
    "artifacts/qa/browser-results.json", "artifacts/qa/browser-final.json",
)
EDITED = ("README.md", "buildstencil/outcomes.py", "tests/test_trials.py",
          "docs/implementation-backlog.md", "docs/pilot-results.md", "docs/operating-guide.md")


def main():
    base = Path("artifacts/BuildStencil-technical-preview.zip")
    if verify(base)["sha256"] != ORIGINAL:
        raise ValueError("Expected the original technical preview")
    with ZipFile(base) as z:
        entries = {name:z.read(name) for name in z.namelist() if name!="SHA256SUMS.txt"}
    for path in EDITED + ADDITIONS:
        entries[path] = Path(path).read_bytes()
    results = json.loads(entries["artifacts/qa/field-comparison.json"])
    if results["source"] != "synthetic" or results["participants"] or len(results["devices"]) != 2:
        raise ValueError("Expected only the synthetic comparison")
    for version, checksum in results["artifacts"].items():
        if checksum != hashlib.sha256(entries[f"artifacts/pilot/{version}.zip"]).hexdigest():
            raise ValueError("Release does not match comparison")
    receipt = Path("artifacts/overnight-20261214-final/verified.json")
    if receipt.exists():
        data = json.loads(receipt.read_text(encoding="utf-8"))
        if (data["status"]!="passed" or data["calls"] or data["iterations"]!=2
                or data["elapsed_seconds"] < 28800 or data["first_pid"]==data["second_pid"]):
            raise ValueError("Incomplete overnight receipt")
        for name, checksum in data["signature"].items():
            if hashlib.sha256(entries["buildstencil/"+name]).hexdigest()!=checksum:
                raise ValueError("Receipt does not cover packaged code")
        summary = {k:data[k] for k in ("status","scope","prepared_at","verified_at","elapsed_seconds",
                                       "iterations","calls","checkpoint_times","signature")}
        entries["artifacts/qa/overnight.json"] = json.dumps(summary,indent=2).encode()
    manifest = "".join(hashlib.sha256(v).hexdigest()+"  "+k+"\n" for k,v in sorted(entries.items()))
    out = Path("artifacts/BuildStencil-integrated-preview.zip")
    with ZipFile(out,"w",ZIP_DEFLATED) as z:
        for name, contents in sorted(entries.items()):
            z.writestr(name,contents)
        z.writestr("SHA256SUMS.txt",manifest)
    print(json.dumps(verify(out),indent=2))


if __name__ == "__main__":
    main()
