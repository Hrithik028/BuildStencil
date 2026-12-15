"""Independent local Chrome comparison. No participant or production observations.

The control is a deterministic scan of plain text replies, not a timed human.
Interface answers are read from rendered text only. The same generated inputs
are assigned to both methods in counterbalanced order on two screen sizes.
"""

import hashlib
import json
import math
import random
import re
import statistics
import time
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright
from docs.examples.preview import handler
from buildstencil.pilots import source


SEED = 71390289


def scenarios():
    rng = random.Random(SEED)
    days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    slots = [f"{day}-{time}" for day in days for time in ("08:00", "10:30", "17:45", "19:00")]
    tests = []
    for n in range(6):
        a, b, c, d, e, f, g, h = rng.sample(slots, 8)
        x, y, z = rng.sample(days, 3)
        variants = {
            "one": [[x, y], [x, z], [x]],
            "multiple": [[a, b, c], [b, a, f], [d, a, b]],
            "duplicate_tie": [[d, d, d], [d, f], [f]],
            "pairwise_only": [[x, y], [y, z], [x, z]],
            "blank_person": [[g, h], [], [g, h]],
            "last_veto": [[a, b, c]] * (4 + n) + [[e, f]],
            "long_mixed_case": [[a, *rng.sample([b, c, d, e, f, g, h], 4)] for _ in range(8)],
        }
        for group, rows in variants.items():
            expected = (sorted(set.intersection(*map(set, rows))) if all(rows) else None)
            lines = []
            for row in rows:
                values = [item.upper() if rng.random() < 0.35 else item for item in row]
                rng.shuffle(values)
                lines.append("  " + rng.choice([", ", "  ", ",", " , "]).join(values) + "  ")
            tests.append((group, "\n".join(lines), expected))
    rng.shuffle(tests)
    return tests


def scan_chat(text):
    """Plain-text control. Check each unique first-reply option against every reply."""
    lines = [re.findall(r"[a-z0-9:-]+", row.lower()) for row in text.splitlines()]
    if not all(lines):
        return None
    return sorted(option for option in dict.fromkeys(lines[0])
                  if all(option in person for person in lines[1:]))


def read_result(visible, text):
    lines = visible.splitlines()
    if lines[0] == "Check each entry and try again.":
        return None
    if lines[0] == "No common option":
        return []
    if lines[0] == "Everyone can attend":
        return sorted(label.strip() for label in lines[1].split(","))
    if not lines[0].startswith("Check each column"):
        raise ValueError(f"Unrecognized visual result: {visible[:200]}")
    labels = lines[1].split("\t")[1:]
    ballots = [line.split("\t")[1:] for line in lines[2:]]
    if len(ballots) != len(text.splitlines()) or not labels:
        raise ValueError("Missing people or header labels")
    for person, line in zip(ballots, text.splitlines(), strict=True):
        tokens = re.findall(r"[a-z0-9:-]+", line.lower())
        if person != ["Yes" if label in tokens else "No" for label in labels]:
            raise ValueError("The displayed grid contains a wrong vote")
    return sorted(label for i, label in enumerate(labels) if all(vote[i] == "Yes" for vote in ballots))


def run():
    cases = scenarios()
    report = {
        "source": "automated_browser", "participant_count": 0,
        "note": "Agent checks only. Click latency includes Playwright synchronization. "
                "No inference about human speed, comprehension or adoption.",
        "seed": SEED, "generated_at": datetime.now(timezone.utc).isoformat(), "rows": [],
        "case_types": dict(Counter(group for group, _, _ in cases)),
    }
    with ExitStack() as stack, sync_playwright() as p:
        urls = []
        report["source_digests"] = {}
        for version in ("V1", "B1"):
            endpoint = handler(version)
            endpoint.log_message = lambda *_: None
            server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), endpoint))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            stack.callback(worker.join, 2)
            stack.callback(server.shutdown)
            urls.append(f"http://127.0.0.1:{server.server_port}")
            data = json.dumps(source(version), sort_keys=True, separators=(",", ":")).encode()
            report["source_digests"][version] = hashlib.sha256(data).hexdigest()
        browser = p.chromium.launch(channel="chrome", headless=True)
        report["chrome"] = browser.version
        pages = {url: browser.new_page() for url in urls}
        for i, (group, text, expected) in enumerate(cases):
            cid = hashlib.sha256(text.encode()).hexdigest()[:12]
            start = time.perf_counter()
            control = scan_chat(text)
            report["rows"].append({
                "case": cid, "group": group, "method": "chat_scan", "answer": control,
                "elapsed_ms": round((time.perf_counter() - start) * 1000, 5),
                "correct": control == expected, "expected": expected, "input": text,
            })
            width = 390 if i % 4 in (0, 1) else 1366
            for url in urls[::(-1 if i % 2 else 1)]:
                pg = pages[url]
                pg.set_default_timeout(2500)
                pg.set_viewport_size({"width": width, "height": 850})
                pg.goto(url, wait_until="domcontentloaded")
                submit = pg.get_by_role("button").nth(1)
                method = submit.inner_text()
                row = {"case": cid, "group": group, "method": method,
                       "width": width, "correct": False, "expected": expected}
                try:
                    pg.get_by_role("textbox").fill(text)
                    start = time.perf_counter()
                    submit.click()
                    title = pg.locator("h2:visible, strong:visible").first
                    title.wait_for()
                    visible = title.locator("..").inner_text()
                    row["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
                    answer = read_result(visible, text)
                    row.update(answer=answer, correct=answer == expected,
                               page_overflow=pg.locator("body").bounding_box()["width"] > width + 1)
                except Exception as error:
                    row["error"] = str(error)[:300]
                report["rows"].append(row)
        browser.close()

    report["summary"] = {}
    for method in sorted(set(r["method"] for r in report["rows"])):
        values = [r for r in report["rows"] if r["method"] == method]
        times = sorted(r["elapsed_ms"] for r in values if "elapsed_ms" in r)
        report["summary"][method] = {
            "n": len(values), "passed": sum(r["correct"] for r in values),
            "median_ms": round(statistics.median(times), 5) if times else None,
            "p95_ms": times[math.ceil(len(times) * .95) - 1] if times else None,
            "false_unanimity": sum(not r["expected"] and bool(r.get("answer")) for r in values),
            "wide_page_count": sum(bool(r.get("page_overflow")) for r in values),
        }
    output = Path(__file__).resolve().parents[2] / "artifacts/qa/organizer.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    if len(report["summary"]) != 3 or not all(r["correct"] for r in report["rows"]):
        raise SystemExit("Inspect missing methods or failed cases in the report")


if __name__ == "__main__":
    run()
