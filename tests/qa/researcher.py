"""Independent simulated organizer. Run python -m tests.qa.researcher from the project root."""

import hashlib
import json
from contextlib import ExitStack
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

from docs.examples.preview import handler, source


# Independent, manually keyed answers. A human trial requires new cases.
CASES = [
    ("after_class", "Mon-16:30, tue-17:15\nTUE-17:15 wed-16:30\ntue-17:15", ["tue-17:15"]),
    ("no_match", "fri-1800 sat-1900\nsat-1900 sun-1200\nfri-1800 sun-1200", []),
    ("several", "sat-am, sat-pm, sun-am\nsat-pm sat-am\nsat-am sat-pm", ["sat-am", "sat-pm"]),
    ("duplicates", "wed-eve wed-eve\nthu-eve wed-eve\nthu-eve", []),
    ("long", "w1 w2 w3 w4 w5\nw1 w3 w5\nw3 w4\nw3 w2 w1\nw4 w5 w3\nw3 w2", ["w3"]),
]
AMBIGUITIES = [
    ("different_times", "Mon 9am\nMon 3pm"),
    ("colon_times", "Tue 11:30\nTue 15:00"),
    ("spaced_period", "Thu 9 AM\nThu 10 AM"),
    ("empty_participant", "wed\n\nwed"),
    ("prose", "Mon or Fri\nTue or Sat"),
    ("negative", "not wed\nwed"),
]


def exercise(page, version, name, text, expected):
    page.locator("#rows").fill(text)
    page.locator("#submit").click()
    out = page.locator("#result")
    out.wait_for(state="visible")
    shown = out.inner_text()
    if out.get_attribute("class") == "error":
        result = None
    elif version == "B1":
        # Examine visible column headers and Yes/No cells as a grid user would.
        labels = out.locator("tr").first.locator("th").all_inner_texts()[1:]
        rows = [r.locator("td").all_inner_texts() for r in out.locator("tr").all()[1:]]
        result = [key for key, cells in zip(labels, zip(*rows, strict=True), strict=True)
                  if all(cell == "Yes" for cell in cells)]
    else:
        title = out.locator("h2").inner_text()
        if title == "No common option":
            result = []
        elif title == "Everyone can attend":
            result = out.locator("div").first.inner_text().split(", ")
        else:
            raise RuntimeError(f"Unexpected result {title}")
    return {"id": name, "input": text, "result": result, "expected": expected,
            "passed": result == expected, "shown": shown}


def main():
    output = {"source": "agent_simulation", "at": datetime.now(timezone.utc).isoformat(),
              "limit": "Playwright reads visible results. No evidence about human time or task success.",
              "methods": {}}
    path = Path("artifacts/qa/researcher.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        chrome = stack.enter_context(sync_playwright()).chromium.launch(channel="chrome", headless=True)
        stack.callback(chrome.close)
        output["chrome"] = chrome.version
        for version in ("V1", "B1", "V2"):
            app = handler(version)
            app.log_message = lambda *args: None
            server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), app))
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            page = chrome.new_page(viewport={"width": 390, "height": 844})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            canonical = [exercise(page, version, *case) for case in CASES]
            ambiguous = [exercise(page, version, name, text, None) for name, text in AMBIGUITIES]
            reset = page.get_by_role("button", name="Clear")
            reset.click()
            cleared = not page.locator("#rows").input_value() and not page.locator("#result").is_visible()
            page.close()
            result = {"canonical": canonical, "ambiguous": ambiguous, "clear": cleared,
                      "source_sha256": {key: hashlib.sha256(text.encode()).hexdigest()
                                        for key, text in source(version).items()}}
            output["methods"][version] = result
            print(version, "canonical", sum(r["passed"] for r in canonical), "of", len(CASES),
                  "ambiguities not rejected", [r["id"] for r in ambiguous if not r["passed"]],
                  "clear", cleared)
    path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    if not all(run["clear"] and all(r["passed"] for r in run["canonical"] + run["ambiguous"])
               for run in output["methods"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
