# BuildStencil field tests

Run from the repository root after [setup](../docs/operating-guide.md). The case bank and scoring rules follow the [pilot protocol](../docs/pilot-protocol.md). A synthetic test exercises the software. Human outcomes remain unknown until a separate supervised comparison supplies eligible observations.

## Reproduce the technical pilot

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -B -m fieldkit.comparison --seed 872318
& $python -B -m pytest -q fieldkit tests/test_trials.py tests/test_field_observer.py
~~~

The comparison reads V1 and B1 from artifacts/pilot, verifies their saved digests and approved source files, and builds both in local Docker containers. It uses an actual browser on desktop and an emulated phone. For each device, an isolated mission freezes five matched tasks and assigns 15 synthetic slots. The evaluator checks the displayed times or every Yes/No cell against an independent key. It submits through the study page, scores the ledger and reopens it to verify the same decision. Three further withdrawal checks per device exercise answer and timing removal. Each run replaces artifacts/qa/field-comparison.json. Durations describe automation, including copying and input correction.

For an interactive rehearsal without Docker, run the following and open the single-use local URL. Use manual, A or B. The practice versions are simplified HTML implementations. They always produce synthetic data.

~~~powershell
& $python -B fieldkit/fieldkit.py --practice B --case 3
~~~

## M6 overnight verification

**M6 passed.** The final probe started at 10:30:05 on 14 December 2026 and resumed at 00:05:44 on 15 December, Sydney time. A fresh process found the original checkpoint, acquired a new lease and recorded exactly one more checkpoint after 13 missed hourly runs. The four source hashes matched. There were no model calls or promotions. See the [results](../docs/pilot-results.md#m6-overnight-recovery).

The local receipt is `artifacts/overnight-20261214-final/verified.json`. The earlier baseline was superseded when the scorer changed. Preserve both directories. The handoff contains a sanitized summary at `artifacts/qa/overnight.json`.

For a separate run, choose an unused state directory. Run the first command once. Wait until the printed verification time, then run the second command in a new process against the same directory.

~~~powershell
& $python -B fieldkit/overnight.py prepare --project . --state artifacts/night-02
& $python -B fieldkit/overnight.py verify --project . --state artifacts/night-02
~~~

Verification requires at least eight elapsed hours, a local date change, unchanged source hashes and a time before the 72-hour deadline. Inspect any interrupted verification before starting another run. This checks restart behavior after downtime.

## M7 supervised sessions

Use the operating guide to start the service with a bearer token and a separate observer key. Use a study mission that contains verified V1 and B1 releases. Confirm the task and obtain consent through the approved process. Use a private folder outside the repository for all inputs and records. The examples assume the current directory is the repository root and these variables have been set.

| Variable | Value |
| --- | --- |
| $private | Existing private study directory outside the checkout |
| $mid | ID of the active study mission with verified V1 and B1 |
| $revision | Latest mission revision before enrollment |
| $person | One assigned pseudonym from the roster |

1. Generate fresh tasks. Have an independent evaluator verify their answers. Store exactly 15 consenting first-time organizers' pseudonyms in roster.txt, one per line, using only letters, numbers, underscores and hyphens. Keep identity and consent records separate. Agree on access, retention, deletion and withdrawal before beginning.

~~~powershell
& $python -B fieldkit/fieldkit.py --prepare "$private/tasks.json"
& $python -B -m fieldkit.observer --digest "$private/tasks.json"
~~~

2. Register the experiment and freeze randomized assignments. The launcher includes the task digest, manual instructions, answer key and thresholds. It writes the allocation and release bindings to locked.json. Retry a lost response with identical inputs, revision and protocol ID. Never reuse the protocol ID for a changed design.

~~~powershell
& $python -B -m fieldkit.launch --mission $mid --revision $revision --protocol organizer-v1 --tasks "$private/tasks.json" --roster "$private/roster.txt" --output "$private/locked.json"
~~~

3. Run one supervised session at a time. Confirm the live mission, assigned slot and verified release. A and B automatically launch the matching local Docker preview. The control displays the chat alone. After the operator confirms readiness, open the printed link once in a clean private window. Keep the terminal, keys and allocation hidden. The timer starts when the server releases the replies and stops on receipt of the first valid submission. Local transport and app loading count toward elapsed time. A 120-second timeout ends the task.

~~~powershell
& $python -B -m fieldkit.launch --mission $mid --manifest "$private/locked.json" --participant $person --output "$private/$person.json"
~~~

4. Check the first answer, assistance and any false claim of unanimity. Collect feedback separately, before revealing scores. Stop further exposure immediately after a false claim. Validate locally before using the explicit submission command. The latter rechecks the original registration, current bindings, assignment and observation time, then requests approval, signs the record and submits to the local service.

~~~powershell
& $python -B -m fieldkit.observer --mission $mid --manifest "$private/locked.json" --record "$private/$person.json"
& $python -B -m fieldkit.observer --mission $mid --manifest "$private/locked.json" --record "$private/$person.json" --submit
~~~

5. Withdrawal erases the answer and duration and leaves the slot missing. The adapter never submits a withdrawn session. Use only the approved exclusion and replacement procedure in the [operating guide](../docs/operating-guide.md) for withdrawals, interruptions, corrections or replacements. Excluded withdrawal records can omit timing by sending null. Use the service directly for replacement assignments outside the original manifest.
6. Inspect the experiment results and mission report. A success requires a correct unaided answer within 60 seconds. Compare each method out of five. An alternative needs four or more successes, at least one additional success over manual, no guardrail breach and a unique eligible lead. Incomplete evidence stays unknown. Record one next research question and test any revision on fresh cases. Keep observer secrets, raw records and private databases out of handoffs.

