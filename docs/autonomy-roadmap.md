# BuildStencil autonomy roadmap

Updated 19 December 2026. This is the execution order for the [product plan](buildstencil-plan.md). The [engineering ledger](implementation-backlog.md) tracks what has run. M25 is implemented. M26–M38 are proposed work orders. Their numerical thresholds are proposed release criteria to freeze before collecting data.

## Definition of done

An owner supplies a problem, scope, constraints, success measure, acceptable sources and spending limit once. Stencil either returns a reproducible artifact and a decision with evidence, or stops with a specific unresolved dependency, reserved budget and a safe resume instruction. Track three different results for every attempt.

* **Engineering success** requires a runnable artifact, independent checks, sealed replay and no unplanned human intervention.
* **Decision quality** requires disconfirmation attempts for each hypothesis, a common frozen evaluation and a justified choice, tie or rejection. Correct refusal counts separately from a build.
* **Outcome success** requires eligible observations for the exact release against a baseline. A passing benchmark, elapsed time, model preference or automated browser session cannot establish user benefit.

Record each run's commit, environment, brief hash, source dates, hypothesis IDs, worktree bases, call and time limits, actual spend, intervention count, evaluation hashes, failures and rollback target. Keep raw data in private storage. Commit a redacted summary and reproduction instructions. Count every started run in its cohort, including crashes. Fixes enter a new cohort.

## Current gates and execution order

1. **Start now** with M25 and M21. Run the [continuity commands](continuity.md) before trusting any dashboard. In parallel do M26 and M27. Each fits a separate change with no shared database migration.
2. **After the first verified recovery** do M28, M29 and M30 in order. Use M31 to measure the complete loop. Retain the existing supervisor as the fallback until the new route passes.
3. **While evidence accumulates** run M32 and M33 independently. Start M34 only on an approved environment. Run M35 before collecting new participant data through any new intake path. The existing supervised field kit remains usable.
4. **Before expanding unattended deployments** complete M36 and M37. M38 consumes frozen results from all claimed capabilities. Publish a narrower support matrix if a platform, target or study remains unverified.

### Close existing work first

| Gate | Next experiment and evidence needed | Stop or recovery |
| --- | --- | --- |
| M7, M23 · participant outcomes | Follow the [field protocol](pilot-protocol.md) with five matched sets of control, A and B. Collect 15 valid consented sessions, bind observations to digests and replay the decision after reopening. Report accuracy within 60 seconds, missing sessions, false unanimity and withdrawals by arm. | Leave the recommendation on hold for missing consent, an identity mismatch or incomplete coverage. A valid tie completes the study without proving superiority. |
| M13, M20 · discovery and generalization | Regrade the six partial discovery plans against explicit disproof conditions. Seal a fresh cohort before dispatch under M31. Report per-task and per-candidate success separately. | Keep development examples outside the holdout. Retire leaked cases. |
| M14 · search | With a configured search credential run two public queries from approved briefs. Save query scope, retrieval time, excerpt and URL. Repeat with denied host, timeout and quota exhaustion. | Continue with dated approved sources only. Show the search gap. |
| M15 · delegation | Exercise one failing specialist on each of two branches. Verify one replacement within the original path grant and independent review allowance. | Reject a second replacement or expanded ownership. Preserve both parent commits. |
| M16, M17 · platform coverage | Run M32 per runtime and M33 per device. Record exactly which packaging, install and interaction checks ran. | Keep unsupported platforms out of automatic selection. |
| M18, M19 · persistent recovery | Snapshot both the mission store and application volume. Restore to clean locations, compare row counts and business invariants, then rerun a duplicate request. | Hold writes if restore or idempotency fails. Retain the last known good volume. |
| M21 · continuity | Require 29 distinct six-hour slots including both endpoints, no gap above 22,200 seconds and zero model calls. Inspect the actual database with M25. | Preserve failed evidence and restart in a fresh directory. Never backfill slots. |
| M22 · hosted rollback | Run M34 on an authorized temporary target. Record routing, write reconciliation, checksums and outage duration. | Keep public routing disabled until the target and exposure are explicitly approved. |
| M24 · learning | Compare repair guidance on and off against the same new problems, with the same budgets, runner and judge. Alternate execution order. The three previous pairs tied. | Keep learning opt-in if results are ambiguous or costs or guardrails regress. |

## Work orders

Each owner below is an engineering role. Use a separate branch and worktree for each change. Land schema changes first with backward reads. Give builders only public examples. Keep holdouts, release signing and promotion permissions with independent evaluators. Estimates cover engineering days and exclude wall-clock studies.

### M25 · Audit missed work from durable events

**Implemented · scheduler owner · depends on M6 and M21 instrumentation.** Run the [read-only audit](continuity.md). Compare each deliverable timestamp in revision order against the mission start, wall clock and six-hour slots. Reject duplicate slots, clock regression, excess gaps and model charges. A late inspection of a completed week must still pass. The audit trusts the local database and does not authenticate the host clock.

Run `python -m pytest -q tests/test_endurance_audit.py tests/test_operations.py`. Retain JSON, task result and slot count. If a report is unreadable, inspect the original database before resuming. The local-copy launcher isolates the job from removable project storage.

### M26 · Automatic recovery between worker attempts

**Partial implementation · scheduler owner · M25 · 3 days.** The scheduler now records reserved, dispatched, external-write and reviewed stages for opted-in missions. It stores reviewed output with a checksum, verifies saved release digests and finishes that output atomically after lease expiry. Expired dispatched work can use the existing bounded retry. An interrupted external-write stage pauses for inspection. It does not yet reconcile every file-producing worker boundary or provide a full crash-injection matrix.

Run `python -m pytest -q tests/test_scheduler_attempts.py tests/test_scheduler.py tests/test_recovery.py`. Current focused results are 14 passed. Before closing M26, kill the process at each boundary three times with two competing supervisors. Require one accepted artifact, no duplicate external effect, no increase in budget and a terminal state for all 12 runs. Save an event timeline per run. Disable automatic retries on mismatch and expose the last safe stage.

### M27 · Capability and cost preflight

**Partial implementation · planner owner · M8, M17 · 2 days.** The [preflight command](../buildstencil/preflight.py) checks route, call and review budget, disk, Git, agent executable, runtime image, public research permission and deadline before coordinator dispatch. It returns structured blockers and an offline investigation option.

Run `python -m pytest -q tests/test_preflight.py`. The current tool checks available local conditions but does not yet verify runtime adapters, mobile tooling, exact evaluation and cleanup costs, or revalidate a signed capability manifest at each dispatch. Keep M27 open until those cases deny before any external call or worktree creation.

### M28 · Continuous research that changes decisions

**Partial implementation · research owner · M14, M27 · 4 days.** The research loop records dated source snapshots, fingerprints, changed sources, affected hypotheses, quoted claims and reviewer findings. It refreshes approved sources on cadence and avoids rebuilding when evidence is unchanged. A persistent claim ledger with explicit contradiction links, next-review dates and parser fallback is still needed.

Replay unchanged, corrected, retracted and conflicting source snapshots. Require no new build on identical content, a traceable revision for each changed claim and a hold on unresolved critical conflicts. Save a claim diff with the next experiment. Revert to the last reviewed snapshot on parser failure and expose its age.

### M29 · Competing causal hypotheses

**Partial implementation · experiment designer · M28 · 3 days.** Research records competing causes and falsifiers. The M31 harness can freeze randomized pairs and hide allocation from a separate judge. Automatic ranking of minimum discriminating interventions remains open.

Use six domains including a case better served by a checklist and one with insufficient evidence. A blind reviewer must distinguish the predicted observations for every pair. Reject cosmetic variants, unmeasurable goals and tests that favor one interface. Keep the rejected proposal with its reason and replan once within budget.

### M30 · Independent teams and selective iteration

**Partial implementation · coordinator owner · M15, M26, M29 · 4 days.** Independent worktrees, bounded path grants, distinct parents and shared benchmark checks already run. M26 now persists a reviewed scheduler result across lease expiry. The full crash-injection matrix, fairness and multi-mission privacy gates remain open.

Inject overlap, a stalled specialist, a dirty checkout and a rejected repair. Verify no cross-branch writes, no lost owner changes and no cleanup of unrelated worktrees. Save the dependency graph, commit map and review receipts. On conflict stop the affected branch and continue only independent tasks.

### M31 · Blind end-to-end benchmark and history trial

**Partial implementation · evaluation owner · M20, M24, M30 · 5 days plus runs.** The [freeze and blind scorer](cohort.md) is implemented and tested. No 24-run cohort has been dispatched.

Require at least ten unaided successes per arm, at least two in each class and zero guardrail breaches for that arm to qualify. Publish the paired table, discordant counts and uncertainty. Treat these 12 pairs as exploratory. Before defaulting to learning, size a fresh confirmation cohort from the observed discordance and require the predeclared 95% interval for paired improvement to exclude zero with no increase in median calls. Keep history off if inconclusive.

### M32 · Runtime adapters with conformance tests

**Partial implementation · runtime owner · M27 · 4 days per adapter.** The [runtime fixture conformance command](../buildstencil/conformance.py) passed on the local Docker engine for Python and Node on 26 December. Both runtimes passed startup, identity, network isolation, read-only filesystem, archive replay and repeatability. The [saved receipt](runtime-conformance-2026-12-26.json) records the image identities. It still needs two clean-environment runs and failure-injection on Docker.

Rebuild in two clean environments and compare normalized outputs. Test unsupported dependencies, blocked outbound access, resource exhaustion, malformed archives and cleanup after cancellation. Require identical accepted behavior, no host writes outside assigned storage and no orphan workers. Revoke the adapter version on any failure.

### M33 · Device and accessibility acceptance

**Partial implementation · client owner · M16, M32 · 3 days per platform.** The [device acceptance runner](../buildstencil/device_acceptance.py) binds operator observations to the installed APK digest, checks airplane mode and avoids exporting the serial. It has emulator fixture tests. No physical-device journey has been recorded.

Require every critical journey on both devices and no unexpected network requirement. Repeat against the preceding package to establish rollback. A failed upgrade blocks distribution. Track iOS as a separate build, signing, install and restore matrix before advertising it.

### M34 · Stateful hosted release rehearsal

**Partial local implementation · operations owner · M18, M19, M22, M26 · 5 days plus a 24-hour soak.** The [staging rehearsal](../buildstencil/staging.py) copies an SQLite database, applies an additive migration, probes 5%, 25% and 100% traffic stages, injects a failure and reconciles acknowledged writes to the baseline. The [emulation lab](emulation-lab.md) reports seven synthetic writes restored with integrity intact.

The local test does not serve application traffic or touch hosted infrastructure. Complete the real gate on a disposable approved staging target with an application volume, production-shaped reads and writes, failure injection, restore drill and 24-hour soak. Measure rollback within five minutes and verify no duplicate or missing acknowledged writes. Retain the old release until reconciliation finishes.

### M35 · Consent-aware feedback and re-evaluation

**Partial implementation · field evaluation owner · M5, M23 · 4 days.** The [batch intake](../fieldkit/batch.py) requires a separate consent register, locked observed release bindings and signed entries. It is idempotent and redacts withdrawn measurements. Tests use synthetic fixtures. No real participant has been recruited or measured.

Replay a batch twice, mix release versions, revoke consent, submit a stale signature and withdraw after selection. Require idempotent counts, rejected invalid entries and no withdrawn answer or duration in exported results. Preserve only permitted audit metadata. Pause promotion and revert to supervised intake on discrepancies.

### M36 · Multi-mission scheduling and privacy

**Partial implementation · platform owner · M26, M27, M35 · 5 days.** A database-wide concurrency setting now limits claims across concurrent supervisor processes. The service runs two scheduler workers, and per-mission call, download and disk reservations remain in place. Tests served eight missions over four two-slot rounds without starvation.

Run `python -m pytest -q tests/test_scheduler_capacity.py tests/test_scheduler.py tests/test_service.py`. Add an eight-mission sustained fairness and privacy-marker trial, cancellation audit and resource trace before closing this milestone. The concurrency limit does not establish tenant isolation on a shared hosted service.

### M37 · Always-on operation and owner controls

**Partial implementation · reliability owner · M21, M34, M36 · 5 days plus seven real days.** The local service has authenticated mission actions, revision checks, a read-only mission timeline and an authenticated `/scheduler` health endpoint. The supervisor records heartbeat age, stale instances, active leases, shared capacity and next due work. The current Windows continuity trial failed with 9 of 29 checkpoints. An always-on host and seven-day passing run remain unverified.

During a real week restart the service, disconnect the research provider and inject a stale lease. Require outage detection within two heartbeat periods, bounded recovery, no duplicate work and an independent M25 continuity report. Preserve the incident timeline. Disable dispatch on an unresolved lease or broken accounting.

### M38 · Release decision and repeatable support claims

**Partial implementation · independent release reviewer · M31–M37 for claimed capabilities · 2 days.** The [cohort scorer](../buildstencil/cohort.py) reports technical results for a complete frozen benchmark. The [readiness verifier](../buildstencil/readiness.py) checks receipt digests, revision, freshness, the 29-checkpoint continuity gate and observed participant count. Tests cover tampering, stale evidence and incomplete gates. Receipt origin still needs an independent reviewer, and no full benchmark, passing continuity run or participant outcome currently exists. The clean-checkout release rehearsal remains open.

Reject missing or stale evidence, mismatched release hashes, unexplained interventions and breached guardrails. Require every advertised cell to pass. Revoke a failed cell and restore the previous verified release. Repeat after runtime, evaluator, policy or model changes. Never extrapolate a finite benchmark to every possible task.

## Daily handoff

At the start of each shift, audit continuity, check pending holds and compare remaining calls with review reserves. Pick the earliest unblocked work order. At the end, record the change, test command, observed result, residual risk and next eligible action in the engineering ledger. Reopen failed gates with a fresh run ID. An elapsed deadline ends spending even if a milestone remains open.
