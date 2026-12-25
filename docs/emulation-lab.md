# Staged milestone emulation

Run `python -m buildstencil.emulation --output docs/staged-emulation-2026-12-26.json` from the repository root to replay every remaining milestone gate without contacting participants or deploying publicly.

The [saved run](staged-emulation-2026-12-26.json) is explicitly marked `synthetic_emulation`. It records which scenario ran, its expected result, and whether it may count toward release. **No emulated result counts as release evidence.**

| Milestone | Emulated scenario | What it establishes |
| --- | --- | --- |
| M21 | Advance a fake clock across 29 six-hour slots | Audit math and checkpoint recording can pass. It does not establish a week of real uptime. |
| M26 | Crash after a result is reviewed, expire the lease, restart the scheduler | The saved result completes once without a second dispatch. |
| M27 | Remove deadline, call and disk capacity before dispatch | Preflight returns blockers without dispatch. |
| M28 | Change one source and refresh the research snapshot | The change is detected and dependent hypotheses reopen. |
| M29 | Build alternative hypotheses against the current process | Distinct interventions and a control remain present. |
| M30 | Commit separate candidates in isolated Git worktrees | One candidate's files do not appear in the other branch. |
| M31 | Freeze 12 synthetic problems and score 24 synthetic receipts | Allocation, blind scoring and tie handling execute. This is not an independent build cohort. |
| M32 | Read the saved Python and Node Docker fixture report | Both local fixtures passed. Clean-environment and failure-injection checks remain open. |
| M33 | Emulate ADB responses for seven Android journeys | The observation and hold path executes. No emulator or device was contacted. |
| M34 | Migrate a disposable SQLite copy, probe 5%, 25% and 100%, fail after seven writes, reconcile and return to the baseline | The local write-recovery logic preserved acknowledged synthetic writes. It did not use a hosted target or production traffic. |
| M35 | Sign fixture observations with an emulation-only key, replay the batch, and withdraw one entry | Duplicate intake is idempotent, withdrawal retracts one result, and historical measurements are redacted. No participant data was used. |
| M36 | Schedule eight synthetic missions through two competing supervisors over four rounds | The shared two-slot limit is enforced and all eight missions receive work. |
| M37 | Advance a fake clock past heartbeat expiry and create a new supervisor | The stale supervisor is visible while the restarted one is live. No always-on host was monitored. |
| M38 | Submit simulated receipts to the evidence verifier | The verifier holds the release because simulated receipts cannot satisfy real continuity or participant gates. |

Use the full pytest suite to check automated regressions. Use the emulation report to rehearse cross-component behavior. Use separately sourced, independently reviewed evidence for real-world milestone acceptance.
