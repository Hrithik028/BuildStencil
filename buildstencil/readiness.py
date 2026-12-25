"""Fail-closed verifier for a proposed BuildStencil support matrix."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re


REQUIRED_GATES = {"technical", "continuity", "participant_outcome"}


def _time(value):
    if not isinstance(value, str):
        raise ValueError("Invalid receipt time")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Receipt times must include a timezone")
    return parsed.timestamp()


def evaluate(manifest, root, *, now=None):
    """Check receipt bytes, revision, freshness and external outcome requirements."""
    root = Path(root).resolve()
    if not isinstance(manifest, dict) or not re.fullmatch(
            "[0-9a-f]{40}", manifest.get("revision", "")):
        raise ValueError("Invalid release revision")
    claims = manifest.get("capabilities")
    gates = manifest.get("gates")
    if not isinstance(claims, list) or not claims or not isinstance(gates, dict):
        raise ValueError("Need capabilities and all three release gates")
    if len({row.get("id") for row in claims if isinstance(row, dict)}) != len(claims):
        raise ValueError("Duplicate capability")
    issues, checked = [], []
    for missing in sorted(REQUIRED_GATES - set(gates)):
        issues.append("gate:" + missing + ":missing")
    for extra in sorted(set(gates) - REQUIRED_GATES):
        issues.append("gate:" + extra + ":unexpected")

    def receipt(entry, expected, category):
        if not isinstance(entry, dict) or set(entry) != {"path", "sha256"}:
            issues.append(f"{category}:invalid_reference")
            return None
        if (not isinstance(entry["path"], str) or not entry["path"]
                or not isinstance(entry["sha256"], str)
                or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])):
            issues.append(f"{category}:invalid_digest")
            return None
        path = (root / entry["path"]).resolve()
        if root not in path.parents:
            issues.append(f"{category}:path_escape")
            return None
        try:
            raw = path.read_bytes()
        except OSError:
            issues.append(f"{category}:missing_receipt")
            return None
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            issues.append(f"{category}:digest_mismatch")
            return None
        try:
            proof = json.loads(raw)
            valid = (proof["revision"] == manifest["revision"]
                     and proof["result"] == "passed"
                     and proof.get("evidence_class") == "real"
                     and proof["blockers"] == []
                     and type(proof["interventions"]) is int and proof["interventions"] == 0
                     and _time(proof["tested_at"]) <= now
                     and _time(proof["expires_at"]) > now)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            valid = False
        if not valid:
            issues.append(f"{category}:stale_or_failed")
            return None
        checked.append(dict(category=category, path=entry["path"], sha256=entry["sha256"]))
        return proof

    now = datetime.now(timezone.utc).timestamp() if now is None else now
    for claim in claims:
        if (not isinstance(claim, dict) or set(claim) != {"id", "label", "evidence"}
                or not isinstance(claim["id"], str) or not claim["id"].strip()
                or not isinstance(claim["label"], str) or not claim["label"].strip()
                or not isinstance(claim["evidence"], list) or not claim["evidence"]):
            issues.append("capability:invalid_entry")
            continue
        valid = []
        for ref in claim["evidence"]:
            proof = receipt(ref, claim["id"], "capability:" + claim["id"])
            if proof and proof.get("capability") == claim["id"]:
                valid.append(proof)
        if not valid:
            issues.append("capability:" + claim["id"] + ":unverified")
    for gate in sorted(REQUIRED_GATES):
        proof = receipt(gates.get(gate), gate, "gate:" + gate)
        if proof is None or proof.get("gate") != gate:
            issues.append("gate:" + gate + ":unverified")
            continue
        if gate == "continuity" and (
                proof.get("source") != "elapsed_host" or proof.get("checkpoints") != 29
                or proof.get("calls") != 0
                or type(proof.get("max_gap_seconds")) not in (int, float)
                or not math.isfinite(proof["max_gap_seconds"])
                or proof["max_gap_seconds"] > 22200):
            issues.append("gate:continuity:incomplete")
        if gate == "participant_outcome" and (
                proof.get("source") != "observed" or type(proof.get("participants")) is not int
                or proof["participants"] < 15):
            issues.append("gate:participant_outcome:insufficient_observations")
    return dict(verdict="ready" if not issues else "hold", revision=manifest["revision"],
                capabilities=len(claims), gates=sorted(gates), issues=sorted(set(issues)), evidence=checked,
                trust="Receipt hashes detect edits. An independent reviewer must authenticate receipt origin.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        bundle = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
        result = evaluate(bundle, args.manifest.parent)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        parser.error("Invalid or unreadable readiness bundle")
    print(json.dumps(result, indent=2))
    raise SystemExit(int(result["verdict"] != "ready"))


if __name__ == "__main__":
    main()
