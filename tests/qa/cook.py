"""Matched simulated cooking tasks. Run from the repository root with
python -m tests.qa.cook. Runs reviewed pilot templates on temporary loopback ports.
"""

import argparse
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

from buildstencil.browser import chrome_path
from buildstencil.pilots import source
from docs.examples.preview import handler


# Independently worked answers. Match in display order and compare complete cells.
# Each recipe has its own serving count, amounts, expected total and per-serving key.
RECIPES = [
    ("pancakes for guests", 4, 7, "1 1/2\n2\n.25\n3/4",
     ["21/8", "7/2", "7/16", "21/16"], ["3/8", "1/2", "1/16", "3/16"]),
    ("reduce soup batch", 8, 3, "1.25\n480\n1/3\n1½",
     ["15/32", "180", "1/8", "9/16"], ["5/32", "60", "1/24", "3/16"]),
    ("bread with recurring thirds", 3, 8, "2/3\n310\n.125\n⅛",
     ["16/9", "2480/3", "1/3", "1/3"], ["2/9", "310/3", "1/24", "1/24"]),
    ("halve spice blend", 12, 6, "0.1\n1⅓\n1 / 2\n0.30",
     ["1/20", "2/3", "1/4", "3/20"], ["1/120", "1/9", "1/24", "1/40"]),
    ("maximum guests", 1, 48, "1/6\n2 1/4", ["8", "108"], ["1/6", "9/4"]),
    ("metric reduction", 6, 2, "180\n90\n0.75", ["60", "30", "1/4"], ["30", "15", "1/8"]),
    ("unchanged portions", 4, 4, "0.625\n4", ["5/8", "4"], ["5/32", "1"]),
]
INVALID = ["", "1/0", "-2", "0", "1\n\n2", "1 cup", "0x10", "1 3/2", "1e9", "1,5", "1\n" * 33]


@contextmanager
def preview(version, existing):
    if existing:
        yield "http://127.0.0.1:8744" if version == "S1" else "http://127.0.0.1:8745"
        return
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(version)) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(2)


def check_variant(browser, version, existing):
    assertions = []

    def record(name, actual, expected):
        assertions.append({"name": name, "passed": actual == expected, "actual": actual, "expected": expected})

    with preview(version, existing) as url:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(5000)
        page.goto(url)
        result = page.locator("#result")
        submit = page.locator("#submit")
        amounts = page.locator("#rows")

        def enter(start, goal, rows):
            page.locator("#start").fill(str(start))
            page.locator("#target").fill(str(goal))
            amounts.fill(rows)
            submit.click()
            result.wait_for(state="visible")

        for i, (name, start, goal, rows, total, single) in enumerate(RECIPES):
            if i == 4:
                page.set_viewport_size({"width": 1280, "height": 800})
            enter(start, goal, rows)
            headers = ["Item", "New amount"] if version == "S1" else ["Item", "Per serving", "New amount"]
            expected = [[value] for value in total] if version == "S1" else [list(p) for p in zip(single, total)]
            values = [row.locator("td").all_text_contents() for row in result.locator("tr").all()[1:]]
            visible = [result.locator("h2").all_text_contents(), result.locator("tr:first-child th").all_text_contents(), values]
            record(name, visible, [[f"For {goal} servings"], headers, expected])
            if i == 0:
                record("mobile body fits", page.locator("body").evaluate("b => b.scrollWidth <= innerWidth"), True)
        for rows in INVALID:
            enter(4, 6, rows)
            record(f"reject {rows[:14]!r}", result.locator("strong").count(), 1)
        for target in ("0", "49", "2.5"):
            page.locator("#target").fill(target)
            amounts.fill("1")
            submit.click()
            record(f"invalid serving count {target}", result.is_hidden(), True)
        enter(4, 6, "2.5")
        record("recover after invalid input", result.locator("td").last.inner_text(), "15/4")
        amounts.fill("3")
        record("editing clears stale answer", result.is_hidden(), True)
        page.locator("#example").click()
        submit.click()
        result.wait_for(state="visible")
        record("example makes three rows", result.locator("tr").count(), 4)
        page.get_by_role("button", name="Clear").click()
        record("reset removes old results", [result.is_hidden(), amounts.input_value()], [True, ""])
        page.close()

    return {
        "digest": None if existing else sha256(json.dumps(source(version), sort_keys=True).encode()).hexdigest(),
        "passed": sum(case["passed"] for case in assertions), "total": len(assertions), "checks": assertions,
    }


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--existing", action="store_true", help="Inspect previews on ports 8744 and 8745")
    args = cli.parse_args()
    root = Path("artifacts/qa")
    root.mkdir(parents=True, exist_ok=True)
    report = {
        "source": "simulated", "time": datetime.now(timezone.utc).isoformat(),
        "limits": "Functional browser checks only. No participant benefit, speed or preference is inferred.",
        "versions": {},
    }
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=chrome_path(), headless=True)
        try:
            report["browser"] = browser.version
            for version in ("S1", "T1"):
                item = report["versions"][version] = check_variant(browser, version, args.existing)
                failures = [check["name"] for check in item["checks"] if not check["passed"]]
                print(version, item["passed"], "/", item["total"], "failed", failures)
        finally:
            browser.close()
    output = root / ("cook-existing.json" if args.existing else "cook.json")
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if any(item["total"] != item["passed"] for item in report["versions"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
