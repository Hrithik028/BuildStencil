import json
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import urlopen, Request

from fieldkit import cases, digest, field, INSTRUCTIONS, key, METHODS, practice, serve, Session


class SessionChecks(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.test = Session(cases(42)["single"], "A", clock=lambda: self.now)
        self.start = lambda: self.test.act("start", {"consent":True})

    def test_matched_cases(self):
        for seed in range(100):
            for i, rows in enumerate(cases(seed).values()):
                counts = Counter(label for row in rows for label in set(row))
                expected = sorted(x for x in counts if counts[x] == len(rows))
                self.assertEqual(len(expected), [1,0,2,0,1][i])
                self.assertEqual(key(rows), expected or ["none"])
                for m in METHODS:
                    self.assertEqual(practice(seed, i, m).rows, rows)

    def test_consent_and_start_once(self):
        for bad in (False, 1, "yes", None):
            with self.assertRaises(ValueError):
                self.test.act("start", {"consent":bad})
        with self.assertRaises(ValueError):
            self.test.act("finish", {"answer":"none"})
        self.start()
        with self.assertRaises(ValueError):
            self.start()

    def test_timing(self):
        self.start()
        self.now=60.0001
        self.test.act("finish", {"answer":" NONE "})
        self.assertEqual(self.test.record["answer"], "none")
        self.assertEqual(self.test.record["elapsed_seconds"], 60.0001)
        self.assertEqual(self.test.record["source"],"synthetic")

    def test_timeout(self):
        self.start()
        with self.assertRaises(ValueError):
            self.test.act("timeout", {})
        self.now=120
        self.test.act("finish", {"answer":"none"})
        self.assertEqual(self.test.record["status"],"timeout")
        self.assertIsNone(self.test.record["answer"])

    def test_withdrawal(self):
        self.start()
        self.now=35.5
        self.test.act("withdraw", {"answer":"mon-09:00"})
        self.assertIsNone(self.test.record["elapsed_seconds"])
        self.assertIsNone(self.test.record["answer"])
        with self.assertRaises(ValueError):
            self.test.act("finish", {"answer":"none"})

    def test_first_answer(self):
        self.start()
        for answer in ("", "secret", None, "Name and time"):
            with self.assertRaises(ValueError):
                self.test.act("finish", {"answer":answer})
        def send(_):
            try:
                self.test.act("finish", {"answer":"none"})
                return 1
            except ValueError:
                return 0
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(send,range(16))),1)

    def test_supervised(self):
        rows = cases(2)["multiple"]
        config = dict(cases={"slot":rows},answers={"slot":key(rows)},protocol_id="test",
                      allocation={"p01":{"method":"A","case_id":"slot"}},
                      bindings={"A":digest(b"fixture")}, lock_digest="test-only",
                      source="observed",control_instructions=INSTRUCTIONS)
        with tempfile.TemporaryDirectory() as folder:
            archive=Path(folder)/"sample.zip"
            archive.write_bytes(b"fixture")
            preview="http://127.0.0.1:9001"
            for invalid in ("", "https://example.com", preview+"/other", preview+"@example.org",preview+"?query=yes"):
                with self.assertRaises(ValueError):
                    field(config,"p01",invalid,archive)
            session=field(config,"p01",preview,archive)
            self.assertEqual(session.act("start",{"consent":True})["preview"],preview)
            session.act("finish",{"answer":"none"})
            self.assertEqual(session.record["source"],"pending_review")
            self.assertNotIn("signature",session.record)
            for overrides in ({"source":"synthetic"},{"answers":{"slot":["none"]}},{"lock_digest":""}):
                with self.assertRaises(ValueError):
                    field({**config,**overrides},"p01",preview,archive)
            archive.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                field(config,"p01",preview,archive)

    def test_http(self):
        with serve(self.test) as (url, session):
            origin="http://"+urlsplit(url).netloc
            with urlopen(url) as response:
                self.assertNotIn(session.rows[0][0], response.read().decode())
                self.assertEqual(response.headers["Cache-Control"], "no-store")
            for path in (origin+"/",url+"demo",url+"manifest"):
                with self.assertRaises(HTTPError) as e:
                    urlopen(path)
                self.assertEqual(e.exception.code,404)
                e.exception.close()
            def start(origin):
                return urlopen(Request(url+"start",b'{"consent":true}',
                                      {"Origin":origin,"Content-Type":"application/json"}))
            with self.assertRaises(HTTPError) as e:
                start("http://example.org")
            self.assertEqual(e.exception.code,403)
            e.exception.close()
            with start(origin) as response:
                self.assertEqual(set(json.load(response)),{"replies","preview"})
            with self.assertRaises(HTTPError) as e:
                start(origin)
            self.assertEqual(e.exception.code,409)
            e.exception.close()


if __name__ == "__main__":
    unittest.main()
