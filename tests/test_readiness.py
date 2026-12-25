from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from buildstencil.readiness import evaluate


REV = "a" * 40
NOW = datetime(2026, 12, 20, tzinfo=timezone.utc).timestamp()


def put(root, name, receipt):
    path = root / name
    raw = json.dumps(receipt, separators=(",", ":")).encode()
    path.write_bytes(raw)
    return {"path": name, "sha256": sha256(raw).hexdigest()}


def fixture(root, participant_count=15, checkpoints=29):
    future = datetime.fromtimestamp(NOW + 3600, timezone.utc).isoformat()
    past = datetime.fromtimestamp(NOW - 120, timezone.utc).isoformat()
    capability = put(root, "agent.json", dict(capability="agent", revision=REV, result="passed",
                        evidence_class="real", blockers=[], interventions=0, tested_at=past,
                        expires_at=future))
    gates = {}
    for name in ("technical", "continuity", "participant_outcome"):
        proof = dict(gate=name, revision=REV, result="passed", evidence_class="real",
                     blockers=[], interventions=0,
                     tested_at=past, expires_at=future)
        if name == "continuity":
            proof.update(source="elapsed_host", checkpoints=checkpoints,
                         calls=0, max_gap_seconds=21600)
        if name == "participant_outcome":
            proof.update(source="observed", participants=participant_count)
        gates[name] = put(root, name + ".json", proof)
    return dict(revision=REV, capabilities=[dict(id="agent", label="Bounded agent work",
                   evidence=[capability])], gates=gates)


def test_complete_fresh_evidence_passes_and_incomplete_real_gates_hold(tmp_path):
    manifest = fixture(tmp_path)
    assert evaluate(manifest, tmp_path, now=NOW)["verdict"] == "ready"
    short = fixture(tmp_path, participant_count=0, checkpoints=9)
    result = evaluate(short, tmp_path, now=NOW)
    assert result["verdict"] == "hold"
    assert "gate:continuity:incomplete" in result["issues"]
    assert "gate:participant_outcome:insufficient_observations" in result["issues"]


def test_digest_tampering_revision_and_expiry_block(tmp_path):
    manifest = fixture(tmp_path)
    reference = manifest["capabilities"][0]["evidence"][0]
    (tmp_path / reference["path"]).write_text("{}", encoding="utf8")
    assert "capability:agent:digest_mismatch" in evaluate(manifest, tmp_path, now=NOW)["issues"]
    expired = fixture(tmp_path)
    # Expiry is tested with the clock advanced beyond the receipt lifetime.
    result = evaluate(expired, tmp_path, now=NOW + 7200)
    assert "gate:technical:stale_or_failed" in result["issues"]


def test_path_escape_and_missing_gate_are_held(tmp_path):
    manifest = fixture(tmp_path)
    manifest["capabilities"][0]["evidence"][0] = {"path": "../outside.json", "sha256": "0" * 64}
    del manifest["gates"]["participant_outcome"]
    result = evaluate(manifest, tmp_path, now=NOW)
    assert result["verdict"] == "hold"
    assert "gate:participant_outcome:unverified" in result["issues"]
    assert "capability:agent:path_escape" in result["issues"]
