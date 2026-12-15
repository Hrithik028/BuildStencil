import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from fieldkit.verify_preview import verify


class PreviewCheck(unittest.TestCase):
    def fixture(self, archive, fault=""):
        data = {f"buildstencil/{module}.py":b"fixture" for module in
                ("mission_store","scheduler","coordinator","research","trials","worktrees","mission_report")}
        for domain,folder,versions in (("study","pilot",["V1","V2","B1"]),("cook","pilot",["S1","T1"]),
                                       ("reading","live-smoke",["A-4","B-4"])):
            entries=[]
            for version in versions:
                data[f"artifacts/{folder}/{version}.zip"]=version.encode()
                entries.append(dict(version=version,status="verified",digest=hashlib.sha256(version.encode()).hexdigest()))
            report=dict(recommendation="V1" if fault=="recommendation" else None,releases=entries)
            data[f"artifacts/qa/{domain}-report.json"]=json.dumps(report).encode()
        if fault=="binding":
            data["artifacts/pilot/B1.zip"]=b"wrong"
        manifest="".join(f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k,v in data.items())
        if fault=="extra":
            data["extra"]=b"extra"
        if fault=="content":
            data["buildstencil/trials.py"]=b"wrong"
        with ZipFile(archive,"w") as z:
            for k,v in data.items():
                z.writestr(k,v)
            z.writestr("SHA256SUMS.txt",manifest)

    def test_manifest_and_bindings(self):
        with tempfile.TemporaryDirectory() as folder:
            archive=Path(folder)/"fixture.zip"
            self.fixture(archive)
            self.assertEqual(verify(archive)["releases"],7)
            for fault in ("binding","extra","content","recommendation"):
                self.fixture(archive,fault)
                with self.assertRaises(ValueError):
                    verify(archive)

