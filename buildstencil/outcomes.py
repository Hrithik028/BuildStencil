"""Score one frozen comparison without I/O or changes to a recommendation.

The caller supplies trusted verification results and the approved evidence source.
A hypothetical winner is distinct from a proposed promotion. Neither writes state.
"""

from dataclasses import dataclass
from datetime import datetime
from math import isfinite


@dataclass(frozen=True)
class Policy:
    protocol_id: str
    source: str
    control: str
    methods: dict[str, str]  # Method -> locked artifact or control procedure.
    answers: dict[str, list[str]]  # Case -> acceptable canonical answers.
    required_successes: int
    seconds_per_success: float
    minimum_gain: int = 1


@dataclass(frozen=True)
class Trial:
    protocol_id: str
    trial_id: str
    participant_ref: str
    method: str
    artifact_ref: str
    case_id: str
    elapsed_seconds: float | None
    answer: str | None
    assisted: bool
    violation: bool
    status: str
    source: str
    observed_at: str | None


@dataclass(frozen=True)
class Score:
    successes: int
    outcome: str
    missing: tuple[str, ...]
    violations: int
    errors: int
    assisted: int
    timeouts: int
    crashes: int
    durations: tuple[float, ...]
    excluded: int
    replaced: int
    gain: int | None
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Comparison:
    source: str
    scores: dict[str, Score]
    decision: str
    reason: str
    winner: str | None
    promotion: str | None


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _duration(value: object) -> bool:
    return (type(value) is int or (type(value) is float and isfinite(value))) and value >= 0


def validate_policy(policy: Policy) -> None:
    if not _text(policy.protocol_id) or policy.source not in ("synthetic", "observed"):
        raise ValueError("Specify a protocol and evidence source")
    if (not isinstance(policy.methods, dict) or len(policy.methods) < 2
            or not _text(policy.control) or policy.control not in policy.methods
            or not all(_text(k) and _text(v) for k, v in policy.methods.items())):
        raise ValueError("Lock a control and at least one alternative with their versions")
    if not isinstance(policy.answers, dict) or not policy.answers:
        raise ValueError("Provide at least one case")
    for case, answers in policy.answers.items():
        if not _text(case) or not isinstance(answers, list) or not answers or not all(map(_text, answers)):
            raise ValueError("Each case needs acceptable answers")
    for count in (policy.required_successes, policy.minimum_gain):
        if type(count) is not int or not 1 <= count <= len(policy.answers):
            raise ValueError("Success and improvement thresholds must fit the case count")
    if not _duration(policy.seconds_per_success) or policy.seconds_per_success == 0:
        raise ValueError("The time limit must be positive and finite")


def _validate_trial(policy: Policy, trial: Trial) -> None:
    if trial.protocol_id != policy.protocol_id or trial.source != policy.source:
        raise ValueError("Do not mix protocols or evidence sources")
    if not all(map(_text, (trial.trial_id, trial.participant_ref, trial.case_id,
                           trial.method, trial.artifact_ref))):
        raise ValueError("Trial identifiers cannot be empty")
    if trial.case_id not in policy.answers or policy.methods.get(trial.method) != trial.artifact_ref:
        raise ValueError("Trial does not match a locked case and method version")
    redacted = trial.status == "withdrawn" and trial.elapsed_seconds is None and trial.answer is None
    if (not redacted and not _duration(trial.elapsed_seconds)) or any(
        type(flag) is not bool for flag in (trial.assisted, trial.violation)
    ):
        raise ValueError("Invalid duration, assistance or guardrail field")
    if trial.status not in ("answered", "timeout", "crash", "withdrawn", "interrupted"):
        raise ValueError("Unexpected trial status")
    if trial.status == "answered" and not _text(trial.answer):
        raise ValueError("An answered trial needs a response")
    if policy.source == "observed" or trial.observed_at is not None:
        if not _text(trial.observed_at) or datetime.fromisoformat(trial.observed_at).tzinfo is None:
            raise ValueError("Provide a timestamp with timezone for observed evidence")


def _score(policy: Policy, trials: list[Trial], verified: bool, control: Score | None) -> Score:
    slots = {}
    excluded = set()
    for trial in trials:
        if trial.status in ("withdrawn", "interrupted"):
            excluded.add(trial.case_id)
        elif trial.case_id in slots:
            raise ValueError("Duplicate scored case for one method")
        else:
            slots[trial.case_id] = trial

    # Always use frozen case order, including when events arrive out of order.
    attempts = [slots[key] for key in policy.answers if key in slots]
    missing = tuple(key for key in policy.answers if key not in slots)
    answered = [t for t in attempts if t.status == "answered"]
    correct = [t for t in answered if t.answer in policy.answers[t.case_id]]
    hits = sum(not t.assisted and t.elapsed_seconds <= policy.seconds_per_success for t in correct)
    violations = sum(t.violation for t in trials)
    reasons = []
    if not verified:
        reasons.append("unverified")
    if violations:
        reasons.append("guardrail")
    if missing:
        reasons.append("missing_trials")
    elif hits < policy.required_successes:
        reasons.append("below_target")

    gain = None
    if control is not None and not missing and not control.missing:
        gain = hits - control.successes
        if gain < policy.minimum_gain:
            reasons.append("insufficient_gain")

    if violations:
        outcome = "missed"
    elif missing or not verified:
        outcome = "unknown"
    else:
        outcome = "met" if hits >= policy.required_successes else "missed"

    return Score(
        successes=hits, outcome=outcome, missing=missing, violations=violations,
        errors=len(answered) - len(correct), assisted=sum(t.assisted for t in attempts),
        timeouts=sum(t.status == "timeout" for t in attempts),
        crashes=sum(t.status == "crash" for t in attempts),
        durations=tuple(t.elapsed_seconds for t in attempts),
        excluded=len(trials) - len(attempts), replaced=len(excluded.intersection(slots)),
        gain=gain, reasons=tuple(reasons),
    )


def _select(scores: dict[str, Score], control: str) -> tuple[str, str, str | None]:
    if any("unverified" in s.reasons for s in scores.values()):
        return "blocked", "unverified_method", None
    if any(s.missing for s in scores.values()):
        return "unknown", "missing_trials", None

    eligible = {m: s.successes for m, s in scores.items() if m != control and not s.reasons}
    if eligible:
        best = max(eligible.values())
        leaders = [m for m, successes in eligible.items() if successes == best]
        if len(leaders) == 1:
            return "select", "unique_improvement", leaders[0]
    if scores[control].violations:
        return "withdraw", "unsafe_control", None
    if eligible:
        return "tie", "equal_leaders", None
    return "retain", "no_qualifying_improvement", None


def compare(policy: Policy, trials: list[Trial], *, verified: dict[str, str]) -> Comparison:
    """Evaluate one snapshot. Missing verification blocks the entire comparison."""
    validate_policy(policy)
    grouped = {name: [] for name in policy.methods}
    ids, people = set(), set()
    for trial in trials:
        _validate_trial(policy, trial)
        if trial.trial_id in ids or trial.participant_ref in people:
            raise ValueError("Trial IDs and participants must be unique across methods")
        ids.add(trial.trial_id)
        people.add(trial.participant_ref)
        grouped[trial.method].append(trial)

    def score(name: str, control: Score | None = None) -> Score:
        return _score(policy, grouped[name], verified.get(name) == policy.methods[name], control)

    control = score(policy.control)
    scores = {name: control if name == policy.control else score(name, control) for name in grouped}
    decision, reason, winner = _select(scores, policy.control)
    return Comparison(policy.source, scores, decision, reason, winner,
                      winner if policy.source == "observed" else None)
