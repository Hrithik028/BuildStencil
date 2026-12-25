# Independent cohort rehearsal and scoring

The M31 harness freezes an exploratory comparison of repair history against baseline. It does no model dispatch. A separate operator runs the builds and an independent evaluator runs the probes against sealed releases. The benchmark verdict covers this technical cohort only. It cannot certify M38, continuity or participant benefit on its own.

## Freeze before building

Use a private JSON array containing three tasks each of kind cli, api, web and process. Give each a distinct problem, a complete neutral mission brief, and at least two independent probes. One row could look like this shortened example.

~~~json
{
  "kind": "cli",
  "brief": {"problem": "Return the number of complete groups of four in a nonnegative integer."},
  "holdout": [{"input": 15, "expected": 3}, {"input": 16, "expected": 4}]
}
~~~

Choose unseen problems. The evaluator must check semantic novelty and make sure user examples, generated challenges and development data do not overlap the holdouts. Use deterministic JSON outputs and freeze normalization rules in advance. For a procedure, use a predeclared rubric and a blinded reader who records a structured outcome for each input.

~~~powershell
$rev = git rev-parse HEAD
$lock = python -m buildstencil.cohort artifacts/cohort --revision $rev freeze artifacts/cases.json
~~~

Archive the printed lock independently with the revision, model, runtime digests, policy, judge version and history snapshot. Keep private.json and the cases inaccessible to workers. Give only queue.json to the dispatcher. It has six history-first pairs and six baseline-first pairs. Process in order using fresh isolated databases and identical environments. Enable the same verified history snapshot only on rows marked history. Grant up to 24 calls and two repairs per run, 576 calls maximum across the whole cohort. Dispatch requires separate budget authorization. Never substitute another run for a crash.

## Blind the judge

Give the evaluator only probes.json and token-indexed artifacts stripped of allocation labels, plus public task requirements. Exclude the treatment, dispatch order and history metadata. Replay each release independently before recording observations. A trusted recorder joins the results to the scheduler ledger by token. Produce a JSON array with 24 rows. Example field values below are illustrative. Replace each placeholder with the actual value.

~~~json
{
  "token": "opaque allocation token",
  "run": "unique mission ID",
  "revision": "40-character frozen Git revision",
  "lock": "printed plan digest",
  "artifact": "64-character lowercase SHA256 of the evaluated artifact",
  "calls": 8,
  "repairs": 0,
  "interventions": 0,
  "violations": 0,
  "elapsed_ms": 9250,
  "status": "finished",
  "replay": true,
  "observations": [3, 4]
}
~~~

Use timeout, crash or held for an unfinished attempt, with its actual counters and observations so far. Artifact and replay fields may be omitted for unfinished attempts. Verify the scheduler counters, release hashes, judge outputs and treatment assignment before accepting a receipt. The scorer checks structure and matches observed values to locked answers. It trusts the recorder and does not authenticate the receipts or rerun builds.

~~~powershell
python -m buildstencil.cohort artifacts/cohort --revision $rev score artifacts/receipts.json --lock $lock
~~~

Exit 0 means both arms qualified on this benchmark, 1 indicates a hold and 2 rejects invalid input. Each arm needs ten unaided successes, at least two in each class and no guardrail or budget breach. Report discordant pairs, the paired success difference, the exact two-sided conditional binomial probability and median calls. Keep history opt-in regardless of this exploratory result. Use a new independently powered cohort for confirmation.

Run `python -m pytest -q tests/test_cohort.py` to rehearse the allocation and scoring logic offline. These synthetic checks exercise malformed records, failed runs, class minima, blinding and budget breaches. A live 12-problem cohort remains outstanding.
