"""Trusted HTTP probes. This file runs in a separate verification container."""

import http.client
import json
import sys
import time


def fetch(check: dict) -> tuple[int, str]:
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=2)
    try:
        body = check["body_json"].encode("utf-8") or None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        connection.request(check["method"], check["path"], body=body, headers=headers)
        response = connection.getresponse()
        data = response.read(65537)
        if len(data) > 65536:
            raise ValueError("HTTP response exceeds 64 KiB")
        return response.status, data.decode("utf-8")
    finally:
        connection.close()


def test(check: dict) -> dict:
    result = {"id": check["id"], "passed": False}
    try:
        status, text = fetch(check)
        result["status"] = status
        if status != check["status"]:
            result["error"] = f"Expected HTTP {check['status']}, received HTTP {status}"
            return result
        for fragment in check["body_contains"]:
            if fragment not in text:
                result["error"] = f"Response is missing expected text {fragment!r}"
                return result
        equals = json.loads(check["json_equals"] or "{}")
        nonempty = check["json_nonempty"]
        if equals or nonempty:
            payload = json.loads(text)
            if not isinstance(payload, dict):
                result["error"] = "Expected a JSON object"
                return result
            for field, value in equals.items():
                if field not in payload or payload[field] != value:
                    result["error"] = f"Unexpected JSON value for {field!r}"
                    return result
            for field in nonempty:
                if not isinstance(payload.get(field), str) or not payload[field].strip():
                    result["error"] = f"Expected a non-empty string for {field!r}"
                    return result
        result["passed"] = True
    except (ValueError, OSError, http.client.HTTPException) as error:
        result["error"] = f"Could not read the response ({type(error).__name__})"
    return result


def main() -> None:
    checks = json.load(sys.stdin)
    health = {
        "id": "startup", "method": "GET", "path": "/healthz", "status": 200,
        "body_json": "", "body_contains": [], "json_equals": "", "json_nonempty": [],
    }
    deadline = time.monotonic() + 8
    result = test(health)
    while not result["passed"] and time.monotonic() < deadline:
        time.sleep(0.2)
        result = test(health)
    results = [result]
    if result["passed"]:
        results.extend(test(check) for check in checks)
    print(json.dumps(results))


if __name__ == "__main__":
    main()
