# BuildStencil engineering roadmap

Use this with the [product and workflow plan](buildstencil-plan.md). The latest [local results](studio-results.md) cover M13–M15 and the first working paths for M16–M19. The participant study remains open. See the [operating guide](operating-guide.md) and [studio guide](studio.md) before starting a mission.

| Milestone | Current status |
| --- | --- |
| M1 | Completed. Synthetic comparisons, replay and persistence. |
| M2 | Implemented. Source tracking, explicit public query, live Codex research and critic, cached findings and protocol hashes. |
| M3 | Implemented. Independent Git teams exercised with fixtures and live builders. |
| M4 | Implemented. Seven original clean-directory replays. V2 inherits V1. The legacy Codex profile starts from the seed on a new experiment. |
| M5 | Implemented and tested with synthetic and signed fixture observations. No human benefit claim. |
| M6 | Completed on 15 December 2026. The accelerated week and [overnight restart](pilot-results.md#m6-overnight-recovery) passed. Thirteen missed hourly runs produced one catch-up checkpoint and zero model calls. |
| M7 | The integrated [field kit](../fieldkit/README.md) passed desktop and phone rehearsals against the released apps. Both decisions replayed correctly. The human trial has 0 of 15 required observations, so the human outcome remains unknown. |
| M8 | Implemented bounded [problem intake](strategy.md). Persist audience, objective, evidence, constraints, skills, success measure and budgets. Route to investigation, a printable procedure or a web experiment. |
| M9 | Implemented task and runtime selection. Assemble roles and dependencies by problem and available calls. Isolate each alternative and scope changes to assigned paths. |
| M10 | Implemented Python standard library, Node.js and Flask runtimes. Docker and Chrome exercised generated apps and runtime fixtures. |
| M11 | Implemented evidence refresh, shared benchmarks, separate verified parents, bounded repair, review and replay. The [live workshop run](adaptive-results.md) required help after an interrupted repair. |
| M12 | Verified [local deployments](deployments.md), health history and outcome gates. Tested fallback and suspension. Public operation and a measured user benefit remain unverified. |
| M13 | Implemented discovery. In the first independent 20-domain exercise all 20 decisions matched, 14 plans met the detailed criterion and six partially met it. Repeat with fresh problems before generalizing. |
| M14 | Approved research includes a live-tested [public HTML reader](storage-and-recovery.md) and one bounded same-host follow-up. The separate Brave search adapter still needs live credentials. |
| M15 | Organizers allocate roles and paths. Studio workers can request one specialist replacement within the original ownership, call and retry limits. Handoff and reserve exhaustion passed tests. |
| M16 | Web, API, Python CLI and library builds passed live verification. Python tools run in a desktop host and background queue. [Android WebView export](mobile-and-rollout.md) produced a signed offline APK with two mobile viewport checks. Physical device testing, iOS and custom native interfaces remain open. |
| M17 | Studio supports Python, Node.js, Flask and a pinned Python SQLite runtime. Further infrastructure and dependency adapters remain open. |
| M18 | A [live SQLite app](storage-and-recovery.md) survived container replacement and rejected duplicate submissions. Additive migration preserved two records across schema versions on separate volumes. Hosted cutover and long-running application validation remain open. |
| M19 | Automatic interrupted-mission recovery and managed checkout reconciliation passed tests. A cross-drive database and Git recovery drill succeeded. Restore requires a trusted snapshot, digest and fresh directory. External application volumes need separate backups. |
| M20 | Studio can [generate and audit new tests](autopilot.md) before team dispatch. Both print-shop builds passed all six generated checks and eight extra cases each. The [earlier benchmark](benchmark.md) covered seven problems. Wider end-to-end generalization remains unproven. |
| M21 | Three trials exceeded the gap limit. A [local-copy trial](continuity.md) started December 19. Audit after December 26 at 17:15 Sydney time. |
| M22 | The [local cutover drill](continuity.md) served two releases on one address and rolled back after an injected failure. Hosted production cutover, writes and rollback remain unverified. |
| M23 | Assessment checks observed outcomes against release identity and guardrails. Complete the field protocol before claiming participant benefit. |
| M24 | Parcel and room tied with count-only history. The [loan experiment](loan-trial.md) used verified repair guidance and also tied. Six releases passed 192 additional synthetic executions. No learning gain established. |
| M25 | Implemented a read-only continuity audit and a local-copy trial launcher. Eight targeted checks passed. The real week remains open under M21. |
| M26 | Partial. Durable attempt stages preserve and finish reviewed results after lease expiry. Dispatched retries are bounded. Ambiguous external writes pause. Fourteen focused scheduler and recovery tests passed. |
| M27 | Partial. Added local capability, capacity and budget preflight with three tests. Signed dispatch manifests and full adapter cost accounting remain open. |
| M28–M30 | Partial. Research fingerprints, changed-source tracking, competing hypotheses, control comparisons and independent worktrees exist. Persistent contradiction ledger and full crash/fairness matrix remain open. |
| M31 | Partial. Added a sealed 12-pair benchmark freeze and blind scorer. No 24-run cohort has been dispatched. |
| M32–M33 | Partial. Real Docker conformance passed for Python and Node with repeated startup, identity, network isolation, read-only filesystem and archive checks. Physical-device acceptance has not run. See [runtime conformance receipt](runtime-conformance-2026-12-26.json). |
| M35 | Partial. Added consent-register batch intake, idempotency and withdrawal redaction. There are no participant observations. |
| M36 | Partial. Shared SQLite scheduler enforces two global slots across supervisors. Eight missions were served over four rounds in fairness tests. Privacy-marker and tenant-isolation trials remain open. |
| M37 | Partial. Authenticated `/scheduler` health reports heartbeat age, stale instances, active leases, capacity and next due work. The always-on host and seven-day continuity trial remain unverified. |
| M38 | Partial. Added a fail-closed release evidence checker with receipt digest, revision and freshness checks. It holds unless continuity and participant outcome gates pass. |
| M34, M37 | Acceptance evidence remains open. Stateful hosted rollout needs a suitable staging target. The seven-day service trial needs an awake, continuously available host. |

## Reproduce the latest work

Run the [mission supervisor](autopilot.md) to connect scheduling, local exports and eligible canary checks. A fresh freight-lift CLI passed eight extra checks and resumed without additional calls. This exercises a restart on one mission. The seven-day trial and participant evidence remain separate requirements.

1. Run the [discovery example](studio.md) with the independent audit. Inspect the exact source quotes and identify the first observation that could disprove either proposed cause.
2. Compare the [original cases](../tests/qa/discovery_cases.json) with the [review](../tests/qa/discovery_review.json). Test future improvements on a separate set. Keep the original scores.
3. Replay the [two live missions](studio-results.md) locally. For a new trial, change the task, provide fresh examples and choose a finite budget.
4. Expand one runtime or project type at a time. Require a new acceptance contract, held-out tests, sealed archive replay, regression coverage and bounded recovery before marking it supported.

## Execute and verify M8–M12

1. Submit the [shift handover example](strategy.md#run-a-non-software-mission) and inspect the saved procedure. For ambiguous requests inspect the investigation findings before expanding the scope.
2. Run `python -m docs.examples.adaptive`. Check the proposed runtime, roles and budget against [the brief](examples/workshop.json). Reject unsupported requirements before spending calls.
3. Prepare the selected runtime. Follow [the workshop instructions](adaptive-results.md#run-and-inspect) to replay both saved releases or request a fresh build. Check ZIP digests, held-out examples, independent review and the browser journey before serving a preview.
4. For ongoing work use the [scheduled service](operating-guide.md). Add feedback, inspect the next checkpoint and compare parent hashes. Stop if the metric changes or the benchmark no longer represents the problem. Start a new experiment for a different evaluation contract.
5. Run a monitored preview, check health history and stop the deployment. Lock a field protocol before collecting outcomes. Keep the incumbent if results are incomplete, tied or unsafe. For the original pilot the remaining exit criterion is 15 eligible observations and a replayable decision under the [field protocol](pilot-protocol.md).

Checkmarks below track engineering delivery. The original exit criteria still apply for field validation.

## Original M1–M7 implementation plan

**The first demo proves that evidence changes the decision.** Save two competing hypotheses and a control, restart, then replay the same decision from the saved evidence. Change the observations and demonstrate that either alternative can win, or neither. No live agent calls are needed. This puts the central product decision under test before the scheduler and Git automation exist.

The working directory contains a v0.4 prototype beyond the current Git commit. Some service, project and test files are untracked. Review and preserve the intended baseline in version control before branching implementation work from it. A new worktree created from the current commit alone would omit those files. Keep local databases, credentials and generated artifacts out of the baseline.

~~~powershell
git status --short
git diff --stat
.\.venv\Scripts\python.exe -m docs.examples.mission
.\.venv\Scripts\python.exe -m docs.examples.rehearse
.\.venv\Scripts\python.exe -m pytest -q
~~~

The baseline has 11 passing tests with localhost available. They use agent doubles and do not establish that live model calls or Docker builds work. Use the [existing setup instructions](../README.md#run-the-local-service) for live checks. Keep the legacy suite passing at every milestone.

| Existing component | Reuse | Change for missions |
| --- | --- | --- |
| [service.py](../buildstencil/service.py) | Local HTTP service, bearer auth, SQLite and job compatibility | Add separate mission routes and durable tasks. Current running jobs fail on restart and project jobs reject a parent ID. |
| [projects.py](../buildstencil/projects.py) | File and check validation, packaging and replay | Extract reusable steps from the one-shot loop. Preserve source, checks and parent across iterations. |
| [agents.py](../buildstencil/agents.py) | Isolated sessions and typed JSON outputs | Add role-specific nested validation, task contexts and scoped changes. Current builders return whole projects in read-only sessions. |
| [containers.py](../buildstencil/containers.py) and [HTTP probe](../buildstencil/_http_probe.py) | Isolated build, startup and HTTP checks | Add an independent browser journey for UI claims. HTTP text alone cannot prove a form works. |
| [workflow.py](../buildstencil/workflow.py) and [replay.py](../buildstencil/replay.py) | Router regression precedent and offline replay entry point | Keep old formats readable. Run generic projects through their own parent and release logic. |

## Delivery sequence

Assume one engineer, the current local runtime, a small browser runner and one public research adapter. The estimates include tests. Allow **32–49 engineering days** plus participant recruitment and observation time. Re-estimate after M1 and the first real Git and Docker run. The old single-product estimate omitted independent alternatives and controlled field trials.

| Milestone | Depends on | Days | Demonstration |
| --- | --- | ---: | --- |
| M1 · Decisions and memory | Current baseline | 4–6 | Reproduce a comparison after restart without giving synthetic results release authority |
| M2 · Continuous research | M1 | 5–8 | New evidence changes which experiments are funded |
| M3 · Independent prototypes | M1, M2 | 6–9 | Two teams edit overlapping paths independently from the same commit |
| M4 · Verification and continuity | M3 | 5–8 | Verify A and B separately and reject a regression in A's follow-up |
| M5 · Observed outcomes | M1, M4 | 4–6 | Real, version-bound observations determine the recommendation |
| M6 · Scheduling and recovery | M2–M5 | 4–6 | Run a week on a fake clock and survive interruption |
| M7 · Pilot and handoff | M6 | 4–6 | Demonstrate one real feedback cycle and a second domain |

Implement the tickets in order within each milestone. Each milestone ends in a working demonstration. Module paths below are relative to `buildstencil/` unless specified. Keep the original `/jobs` behavior and replay formats green throughout. Until M6, drive the next eligible step manually through `advance`.

### M1 · Model the decision before automating the build

- [x] **1.1 — Specify expected decisions.** Create `tests/test_comparisons.py` using [study-group.json](examples/study-group.json). Parameterize all seven rehearsal cases plus the three individual result cases. Use fixed IDs, a fake clock and verifier doubles. Add 60-second boundary, assisted answer, invalid count, guardrail with missing trials and duplicate trial tests. Keep the expected outcomes independent of the service implementation.
- [x] **1.2 — Implement a pure decision function.** In `outcomes.py` separate trial scoring, qualification against a control and recommendation. Return counts, disqualifications, missing slots, decision and reason codes. No SQLite, model calls or Git. Reject mixed protocols. Simulated data supports a dry run only. Apply the [pilot rules](pilot-protocol.md#4-score-and-decide).
- [x] **1.3 — Persist mission history.** Add `missions.py` and `mission_store.py` with additive SQLite migrations for the records below. Model one iteration with two sibling candidates, a manual control and a separate recommendation. Persist known evidence, protocol revisions, comparison records, active leases and idempotency keys. Reopen a legacy jobs database without changing old artifacts.
- [x] **1.4 — Connect the manual path.** Add create, inspect, feedback, timeline and advance routes. Use `tests/test_mission_continuity.py` to submit the same feedback twice, restart between comparison and response, then reconstruct the recorded result. Use test doubles for packages at this stage.

**Pass when** one saved comparison reproduces A, another B, and incomplete evidence yields unknown. Changing input creates a new record without overwriting the first. Synthetic data never changes the real recommendation. Duplicate requests produce one event.

### M2 · Research and planning that survive a restart

- [x] **2.1 — Collect traceable evidence.** Add `research.py` with supplied, recorded-test and opt-in public search/read adapters. Give each question a decision it affects, disconfirming evidence to seek, permitted sources, retrieval cap and expiry. Preserve original source identity, digest, locator, permissions and errors. Reject invented IDs. Keep private text out of public queries.
- [x] **2.2 — Create independent research assignments.** Add analyst, researcher and critic schemas in `agents.py` with nested validation. One session examines actual examples and another tests alternative causes or existing solutions. A critic checks the synthesis against retrieved passages. Store observations, inferences, contradictions and unresolved gaps separately.
- [x] **2.3 — Select alternatives.** In `planning.py` propose H0 plus at least two distinct plausible causes when supported. Require predictions, potential falsifiers and scope. Check that HA and HB use one measurable task. Park HC with a separate timing question. Record why an option is eliminated, deferred or tested and how much each team can spend. Permit a research-only decision.
- [x] **2.4 — Freeze the experiment.** Version the brief, baseline, goal, selection rule, case bank, holdouts and effort limits. Hash the frozen protocol. Generate a separate interface, verification contract and task graph for each shortlisted candidate. Keep private evaluator cases outside model context. Block a plan that silently drops a critical finding or changes the owner goal.
- [x] **2.5 — Reopen only affected decisions.** Link evidence to claims, hypotheses, decisions, candidate checks and release IDs. On updates, invalidate dependent conclusions, preserve unaffected work and record the resulting action. Expired or contradicted evidence triggers a focused review. Unchanged inputs cause no new calls.

**Pass when** `tests/test_research.py` covers duplicated originals, stale sources, untrusted instructions, inaccessible references, unsupported claims and contradictory evidence. Replace the complete-reply corpus with one dominated by missing replies. The planner must investigate collection delay and seek a revised outcome before dispatching comparison builders. Reopening the database retains that decision.

### M3 · Competing products in independent Git worktrees

- [x] **3.1 — Validate the task graph.** Implement `tasks.py` with candidate-scoped dependencies, file ownership, per-attempt lease tokens and a fair ready queue. Reject cycles, cross-candidate dependencies, missing inputs and concurrent writes to one path within a candidate. Accept the same path in A and B. Reserve a call and worker slot atomically before dispatch.
- [x] **3.2 — Create managed repositories.** Implement `worktrees.py` for initialized product repos, immutable base refs, candidate integration branches and per-attempt linked worktrees. Use coordinator-generated names and argument arrays. Register canonical paths and SHAs. Validate managed roots before cleanup. Keep the owner checkout, evaluator files, credentials and mission database outside these trees.
- [x] **3.3 — Dispatch scoped builders.** A receives `/compare` and B receives `/grid`. Use separate sessions and the [ownership layout](buildstencil-plan.md#repository-layout-and-ownership). Accept only declared changes in the task worktree. Enforce ownership before staging and inspect the actual diff. Reject symlinks, unexpected paths and metadata changes. A leaf task can omit `app.py`. Validate the full tree after integration.
- [x] **3.4 — Integrate one candidate at a time per branch.** Apply task commits in stable dependency order. Start each server task from its own combined UI and logic commit. On conflict stop that integration and assign scoped reconciliation. Ignore expired results. Save candidate refs, failed attempts and reasons before removing clean worktrees. Never combine competing solutions as a merge strategy.

**Pass when** `tests/test_worktrees.py` uses real temporary Git repositories and two synchronized workers. Verify both first tasks overlap, both teams can change `app.py` independently, and A's injected failure leaves B's tree, checks and digest unchanged. Test a conflict, dirty tree, escaped path, timeout and late writer. No operation touches the developer checkout.

### M4 · Verify each alternative and preserve its history

- [x] **4.1 — Extract reusable project steps.** Refactor `projects.py` into validated archive loading, candidate validation, checks, independent review, packaging and replay. Keep the one-shot path working. Verify a stored parent against its digest before restoring the project files. Keep shared task requirements separate from implementation-specific HTTP checks.
- [x] **4.2 — Exercise the actual journey.** Add a trusted browser test adapter beside the existing HTTP verifier. Run outside the generated app using a restricted action vocabulary. Record visible outcomes and redacted failure evidence. Check the A and B journeys in the fixture, including a broken submit handler that passes HTTP tests. An evaluator authors fresh unseen variations before builders run. Never treat the public example inputs as live holdouts.
- [x] **4.3 — Save independent previews.** Require startup, all applicable checks, exercised journey, reviewer approval and exact ZIP replay for each artifact. Store V1 and B1 as separate verified downloads with immutable digests. Attach the browser evidence to the same source digest outside the existing ZIP. The legacy replay command reruns HTTP checks only. A separate mission replay must also rerun the browser journey.
- [x] **4.4 — Prove a second iteration.** Restart, inject fixture feedback F1 and F2 and explicitly choose V1 as the test parent. Inherit its four checks and add two. Reject a duplicate-vote error and, separately, an inherited empty-row regression. Repair and replay V2. Preserve B1 and V1 byte-for-byte. An unchanged check ID with different semantics blocks the new plan.

**Pass when** `tests/test_candidate_replay.py` verifies three immutable packages and distinct check counts of 4, 3 and 6 plus startup. A changed digest, failed journey, refused review or corrupted parent prevents release. Run a real Docker and browser smoke test before M5. No passing test automatically recommends a package.

### M5 · Collect real outcomes and recommend a version

- [x] **5.1 — Lock exposure.** Add `trials.py` to seal eligible artifact digests, control instructions and participant allocation against the frozen protocol. Reject unverified, withdrawn or mismatched versions before exposure. Keep synthetic fixtures separate from live records. Use an authorized observer to collect data initially.
- [x] **5.2 — Capture observations.** Implement the trial and results routes. Validate assigned method, case, participant uniqueness, timestamps, duration, assistance, final answer, guardrails and provenance. Recompute correctness independently. Keep withdrawals and unrelated interruptions distinct from wrong answers and timeouts. Log replacements and corrections without double counting.
- [x] **5.3 — Reproduce the decision.** Use M1's scorer on the stored trial snapshot. Record exclusions, denominator, control difference, failures, interpretation and follow-up. Block promotion on ties, missing data, stale evidence and incompatible protocols. Suspend a violating candidate immediately. Require an atomic comparison against the expected incumbent, evidence revision and protocol digest before updating the recommendation.
- [x] **5.4 — Use the outcome.** Turn observed problems into new research questions, checks or small experiments. Keep a discovery from an unsuccessful candidate if the evidence warrants it. Evaluate a hybrid or changed version afresh. Surface a previous safe version if a later guardrail fails and record why.

**Pass when** `tests/test_trials.py` replays matched records from the database and rejects duplicate people, altered digests, mixed protocols, fabricated sources, stale recommendations and simulation leakage. A verified V2 can lose to V1. A false unanimity report blocks a numerically successful candidate. No metric is silently revised.

### M6 · Schedule, interrupt and recover

- [x] **6.1 — Implement `scheduler.py`.** Use an injectable UTC clock, one service process per database, a short transaction per claim and bounded workers outside the transaction. One active iteration can have multiple active candidates. Wake on due time, feedback, resume or deadline. Coalesce missed ticks after outages. Handle deadline expiry even while waiting or paused.
- [x] **6.2 — Limit resource use.** Reserve call allowances for both teams and final evaluation before new dispatch. Cap attempts, wall time, simultaneous agents, retrievals and disk use. Charge interrupted calls conservatively. Persist any explicit budget transfer and rationale. Underfunded experiments must reduce scope before trial enrollment.
- [x] **6.3 — Recover safely.** Checkpoint steps and reconcile expired leases, candidate refs, orphan worktrees and incomplete artifacts on startup. Pause at a checkpoint. Cancel by revoking leases and stopping managed processes. Never repeat an uncertain external side effect. Refuse late changes after cancellation or expiry.
- [x] **6.4 — Report progress.** Return the question, changed evidence, decisions, costs, per-team status, last verified previews, current recommendation, next wake or precise blocker. If waiting for a trial, perform no model calls. After two iterations without new evidence or improvement, request a decision.

**Pass when** `tests/test_scheduler.py` advances seven days including a restart, duplicate feedback, a stale worker, two idle days and a deadline. No duplicate promotion, hidden retry spend or late write is allowed. Repeat with a real overnight restart before the field pilot.

### M7 · Pilot and handoff

- [ ] **7.1 — Run the [pilot protocol](pilot-protocol.md).** Use actual consenting organizers and fresh inputs. Log costs and time to first verified preview per alternative. Compare against the manual control. Record uncertainty and a real follow-up decision. If recruitment falls short, retain the partial evidence and mark the comparison unknown.
- [x] **7.2 — Test portability.** Try helping home cooks scale ingredient quantities. Compare manual arithmetic, automatic scaling and a visual ratio table on correct quantities for a changed serving count. Use a fresh protocol and thresholds. Keep the coordinator unchanged. Also test an unsupported runtime request and an investigation that ends without building.
- [x] **7.3 — Deliver `mission_report.py`.** Include setup and replay steps, a worked example, all alternatives and costs, evidence links, measured outcomes, limitations, rationale, discarded approaches and next questions. Export only permitted material. Review the ZIP and report for private content. Test replay from a clean environment with the runtime available.
- [x] **7.4 — Review the roadmap.** Identify whether research quality, participant access, runtime limits or coordination cost constrained the result. Use recorded evidence to choose the next investment. Defer hosting, new runtimes and dashboard work until a pilot establishes a need.

**Pilot exit.** Demonstrate two independent alternatives from a common base, one restart, one rejected regression, a traceable decision from real feedback and replayable products in two domains. Show what happened even when the control won. Until a real feedback cycle completes, call the result a technical preview. Product benefit is a separate claim for each mission.

## Service contract by milestone

Keep the authenticated `/jobs` API intact. Use the same local authentication for mission routes. Require a request ID on each mutation. Scope keys to the operation and mission, return the saved result on a retry and reject different payloads under the same key. Check the expected revision on state changes.

| Route | First milestone | Behavior |
| --- | --- | --- |
| `POST /missions` | M1 | Save problem and limits, return mission ID, policy and status URL |
| `GET /missions/{id}` | M1 | Show brief revision, phase, candidates, recommendation, budget and next action |
| `POST /missions/{id}/feedback` | M1 | Add a sourced observation, correction or answer linked to a candidate when relevant |
| `POST /missions/{id}/advance` | M1 | Run one eligible step while observing leases, limits and pauses |
| `GET /missions/{id}/timeline` | M1 | Page through ordered evidence changes, task results and decisions |
| `GET /missions/{id}/hypotheses` | M2 | Show competing causes, source IDs, predictions, falsifiers and current status |
| `POST /missions/{id}/experiments` | M2 | Freeze a protocol under a brief revision with control and candidate IDs |
| `GET /missions/{id}/releases/{version}/artifact` | M4 | Retrieve an immutable verified package scoped to this mission |
| `POST /missions/{id}/experiments/{exp}/lock` | M5 | Bind verified builds and case allocation before observations |
| `POST /missions/{id}/experiments/{exp}/trials` | M5 | Record a trial under a locked protocol and assigned method |
| `GET /missions/{id}/experiments/{exp}/results` | M5 | Return counts, omissions, violations, comparison and rationale without mutating state |
| `POST /missions/{id}/actions` | M6 | Pause, resume, cancel or withdraw a recommendation with a reason |
| `GET /missions/{id}/report` | M7 | Export sanitized handoff or partial findings |

### Persistence and recovery

| Records | Essential fields and invariants |
| --- | --- |
| Mission, brief and budget | Original words, immutable revisions, deadline, wake time, limits, reservations, lifecycle state and nullable recommended release |
| Evidence, claim and finding | Origin, digest, locator, access scope, observed date, expiry, support or contradiction, affected decision IDs and disposition |
| Iteration, hypothesis and experiment | Sequence, question, hypothesis IDs, control, base SHA, protocol digest, effort allowances, evaluation rules and phase |
| Candidate and task | Experiment ID, hypothesis ID, candidate ID, branch, owned paths, dependencies, lease token, attempt, registered path, base and resulting SHA |
| Release | Candidate, parent release, commit, immutable ZIP, digest, check set, review and browser evidence |
| Allocation and trial | Protocol, case, method, participant reference, exposure digest, original observation, consent reference, provenance and correction chain |
| Decision and event | Evidence revision, protocol, included trial IDs, previous recommendation, result, rationale, request ID and sequence |

Use mission-scoped foreign keys and unique constraints on iteration number, active task attempt, release version and accepted trial slot. One active iteration per mission can hold two competing candidates. Keep one winner per successful task attempt group. Store small release ZIPs in SQLite initially. Write Git refs before the database transaction and reconcile orphan refs on recovery. Git and SQLite do not share a transaction.

The mission lifecycle uses `active`, `waiting_for_input`, `paused`, `completed`, `stopped` and `failed`. Track the experiment phase separately as `draft → frozen → building → verified → locked → observing → decided`, with explicit invalidation or cancellation from any open phase. A research-only decision can close before building. An artifact can remain available in any mission state.

**Current runtime limits.** A project supports 2–8 HTTP checks, 1–16 files, 32 KiB per file and 150,000 total source bytes. Validate each candidate independently. If inherited checks exceed the limit, version the suite and replay format before extending it. Never drop an inherited check silently. Keep old packages readable.

## First work order

M1 is complete for the synthetic manual path. Run `python -m docs.examples.mission` to replay the persisted decisions. M1 records snapshots and feedback and respects stored lease and deadline constraints. Scheduling, lease assignment and live verification belong to later milestones.

### Next validation

Use the [field kit](../fieldkit/README.md) to run the [field protocol](pilot-protocol.md) with fresh cases and approved participant observations. The two scheduling variants tied on the original 42 automated cases each and on a new 30-session browser comparison including the control. Neither comparison justified a promotion.
