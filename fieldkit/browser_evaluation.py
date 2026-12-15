r"""Independent simulated comparison of field-kit practice sessions in Chromium.

From this directory run .\.venv\Scripts\python.exe -X utf8 browser_evaluation.py.
The only standard output is a sanitized JSON summary. No names, answers, raw
messages, URLs, browser traces, screenshots or participant records are exported.
"""
import argparse
import json
import os
import shutil
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import sync_playwright

from fieldkit import practice, serve


METHODS = ("manual", "A", "B")
DEVICES = {
    "desktop": {"viewport": {"width": 1366, "height": 768}},
    "phone": {
        "viewport": {"width": 390, "height": 844}, "has_touch": True,
        "is_mobile": True, "device_scale_factor": 2,
    },
}


class ProbeFailure(Exception):
    """Message is always a fixed error category, never user content."""


def require(condition, code):
    if not condition:
        raise ProbeFailure(code)


def browser_executable():
    candidates = [
        os.environ.get("CHROME_PATH"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chromium"), shutil.which("google-chrome"),
    ]
    return next((str(p) for p in candidates if p and Path(p).is_file()), None)


def retry_until(read, healthy, code, timeout=3.5):
    end = time.monotonic() + timeout
    while True:
        current = read()
        if healthy(current):
            return current
        if time.monotonic() >= end:
            raise ProbeFailure(code)
        time.sleep(0.04)


def new_page(context, url):
    require(urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"}, "nonlocal_origin")
    page = context.new_page()
    page.set_default_timeout(4500)
    page.set_default_navigation_timeout(8000)
    page.goto(url)
    return page


def use(locator, mobile):
    if mobile:
        locator.tap()
    else:
        locator.press("Enter")


def start(page, session, mobile):
    require(session.record is None, "premature_record")
    consent = page.locator("#consent")
    if mobile:
        consent.tap()
    else:
        consent.focus()
        consent.press("Space")
    require(consent.is_checked(), "consent_inaccessible")
    use(page.locator("#start"), mobile)
    replies = page.locator("#replies")
    replies.wait_for(state="visible")
    raw = retry_until(replies.inner_text, lambda text: bool(text.strip()), "missing_replies")
    require(session.record is None, "start_created_record")
    # Each row belongs to one person. A duplicate choice never adds another vote.
    rows = [[item.strip().casefold() for item in line.split(",") if item.strip()]
            for line in raw.strip().splitlines()]
    require(len(rows) >= 2 and all(rows), "invalid_practice_rows")
    return raw, rows


def independent_key(rows):
    # Count distinct voters per slot independently of either presentation.
    voters = Counter(label for person in rows for label in set(person))
    return sorted(label for label, n in voters.items() if n == len(rows))


def copy_replies(page, box, raw):
    # Use Chromium's real selection and paste events, not a direct value assignment.
    page.locator("#replies").click()
    page.locator("#replies").select_text()
    modifier = "Meta" if sys.platform == "darwin" else "Control"
    page.keyboard.press(modifier + "+c")
    box.focus()
    box.press(modifier + "+a")
    box.press(modifier + "+v")
    normalize = lambda s: s.replace("\r\n", "\n").strip()
    retry_until(box.input_value, lambda text: normalize(text) == normalize(raw), "clipboard_mismatch")


def automatic(result, labels):
    # Read only visible candidate output. Validate full labels, including time.
    import re
    text = result.inner_text().casefold()
    if "no common option" in text:
        return []
    positions = []
    for label in labels:
        match = re.search(r"(?<![\w:-])" + re.escape(label) + r"(?![\w:-])", text)
        if match:
            positions.append((match.start(), label))
    require(positions, "unreadable_automatic_result")
    return [label for _, label in sorted(positions)]


def grid(result, rows):
    header = result.locator("table tr").first
    headers = [item.strip().casefold() for item in header.locator("th").all_inner_texts()]
    labels = set(label for row in rows for label in row)
    if len(headers) == len(labels) + 1:
        headers = headers[1:]  # Optional row-number heading.
    require(len(headers) == len(labels) and set(headers) == labels, "grid_headers")
    rendered_rows = result.locator("table tr:has(td)").all()
    require(len(rendered_rows) == len(rows), "grid_row_count")
    common = set(headers)
    for index, rendered in enumerate(rendered_rows):
        cells = [text.strip().casefold() for text in rendered.locator("td").all_inner_texts()]
        if len(cells) == len(headers) + 1:
            cells = cells[1:]
        require(len(cells) == len(headers) and set(cells) <= {"yes", "no"}, "grid_cells")
        supported = {label for label, vote in zip(headers, cells) if vote == "yes"}
        require(supported == set(rows[index]), "grid_changed_votes")
        common.intersection_update(supported)
    return sorted(common)


def interact(page, session, method, mobile, case):
    raw, rows = start(page, session, mobile)
    key = independent_key(rows)
    labels = sorted({slot for row in rows for slot in row})
    if method == "manual":
        # Simulate an organizer crossing out unavailable options from the first reply.
        selected = sorted({x for x in rows[0] if all(x in row for row in rows[1:])})
    else:
        frame = page.frame_locator("#toolframe")
        entry, submit = frame.locator("#rows"), frame.locator("#submit")
        result = frame.locator("#result")
        entry.wait_for(state="visible")
        if case == 0:
            # Recover after accidentally pasting only the first choice twice.
            entry.fill(labels[0] + "\n" + labels[0])
            use(submit, mobile)
            result.wait_for(state="visible")
            retry_until(result.inner_text, lambda s: labels[0] in s.casefold(), "partial_paste")
        copy_replies(page, entry, raw)
        use(submit, mobile)
        result.wait_for(state="visible")
        retry_until(result.inner_text, lambda text: bool(text.strip()), "empty_tool_result")
        if method == "A":
            selected = automatic(result, labels)
        else:
            selected = grid(result, rows)
    require(selected == key, "incorrect_displayed_options")
    require(session.record is None, "tool_created_record")
    answer = selected[0] if selected else "none"
    field = page.locator("#answer")
    field.fill(answer)
    # Ensure a short deliberate pause is covered by the session clock.
    if case == 1:
        page.wait_for_timeout(350)
    require(page.locator("body").evaluate("el => el.scrollWidth <= innerWidth + 1"), "body_overflow")
    use(page.locator("#finish"), mobile)
    record = retry_until(lambda: session.record, lambda value: value is not None, "no_submission")
    require(record.get("status") == "answered" and record.get("source") == "synthetic", "record_provenance")
    require(str(record.get("answer")).casefold().strip() == answer, "answer_mismatch")
    elapsed = record.get("elapsed_seconds")
    require(type(elapsed) in (int, float) and elapsed >= 0, "invalid_clock")
    if case == 1:
        require(elapsed >= 0.2, "clock_excludes_pause")
    return {"rows": rows, "no_match": not key, "multiple_matches": len(key) > 1}


def withdraw(page, session, mobile):
    start(page, session, mobile)
    page.locator("#answer").fill("none")
    use(page.locator("#withdraw"), mobile)
    page.wait_for_timeout(200)
    record = retry_until(lambda: session.record, lambda value: value is not None, "withdrawal_not_acknowledged")
    require(record.get("status") == "withdrawn" and record.get("answer") is None
            and record.get("elapsed_seconds") is None and record.get("source") == "synthetic",
            "withdrawal_kept_response")


def evaluate(seed):
    trials, withdrawals = [], []
    matched, cases = {}, {}
    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, executable_path=browser_executable())
        try:
            version = browser.version
            for device, viewport in DEVICES.items():
                mobile = device == "phone"
                for index in range(6):
                    sequence = METHODS[index % 3:] + METHODS[:index % 3]
                    for method in sequence:
                        row = {"device": device, "method": method, "passed": False}
                        if index < 5:
                            row["case_index"] = index
                            trials.append(row)
                        else:
                            withdrawals.append(row)
                        context = browser.new_context(**viewport, service_workers="block",
                                                      accept_downloads=False)
                        try:
                            spec = practice(seed=seed, case_index=index % 5, method=method)
                            with serve(spec) as (url, session):
                                page = new_page(context, url)
                                if index < 5:
                                    observations = interact(page, session, method, mobile, index)
                                    rows = observations.pop("rows")
                                    require(matched.setdefault(index, rows) == rows, "unmatched_inputs")
                                    cases.setdefault(index, observations)
                                else:
                                    withdraw(page, session, mobile)
                                row["passed"] = True
                        except ProbeFailure as error:
                            row["error"] = str(error)
                        except BrowserTimeout:
                            row["error"] = "interaction_timeout"
                        except Exception as error:
                            row["error"] = type(error).__name__
                        finally:
                            context.close()
        finally:
            browser.close()
    return {
        "source": "synthetic", "browser": version, "seed": seed,
        "scope": "Scripted practice tasks using desktop and emulated phone viewports. No participant outcomes.",
        "design": "Same five independent reply sets for every method and viewport, rotating order.",
        "case_mix": {"distinct_cases": len(matched), "no_match": sum(c["no_match"] for c in cases.values()),
                     "multiple_matches": sum(c["multiple_matches"] for c in cases.values())},
        "methods": {name: {"passed": sum(r["passed"] for r in trials if r["method"] == name),
                           "total": sum(r["method"] == name for r in trials)} for name in METHODS},
        "trials": trials, "withdrawals": withdrawals,
        "passed": all(row["passed"] for row in trials + withdrawals),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=123)
    options = parser.parse_args()
    report = evaluate(options.seed)
    print(json.dumps(report, indent=2, allow_nan=False))
    sys.exit(0 if report["passed"] else 1)
