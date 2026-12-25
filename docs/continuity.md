# Continuity and recovery checks

## Windows endurance run

The first trial missed a slot. Its replacement stopped after the first checkpoint and later recorded a gap of 36,447 seconds. Both runs are ineligible to pass. A successful catch-up cannot repair an earlier gap.

The December 18 run also failed. On December 19 the database still contained one checkpoint. Five complete slots were missing and the gap exceeded 143,000 seconds. Windows had reported error 0x80070002. The saved progress file still said running. Retain the original evidence separately.

The December 19 replacement uses a private copy of the Python package and synthetic fixture on C with the base interpreter. It can run without E. On December 25 the independent database audit found 9 of 29 checkpoints, 17 missed slots and a maximum gap of 167,751 seconds. The Task Scheduler action itself returned zero on its latest invocation. The machine had slept through most scheduled intervals. This trial is incomplete and cannot pass. Preserve the database as evidence. Automatic catch-up does not fill prior slots.

The remaining task entries are due to expire on December 26. A new trial needs an awake, signed-in host for the full week. The task runs with a limited account and stores no password or wake timer.

~~~powershell
$trial = Join-Path $env:LOCALAPPDATA 'BuildStencil\week-20261219-171308'
Get-ScheduledTaskInfo -TaskName BuildStencil-Endurance-20261219-171308
python -B -m buildstencil.endurance $trial --audit
~~~

Run the audit from the checkout. Exit 0 means passed, 1 incomplete, 2 unreadable or invalid input and 3 still running. The audit reads SQLite without advancing the mission. It measures the open gap against the current time until the final checkpoint exists. A successful repeat within a slot adds no checkpoint. The saved JSON status may be older than the live audit. Use the audit and task history as the final evidence.

To start a separate trial run `& .\scripts\endurance.ps1 -LocalCopy` from the repository root. The launcher prints the trial path. Without the switch it uses the checkout and requires that drive throughout. Passing requires 29 distinct checkpoints including both endpoints, maximum gap 22,200 seconds and zero model calls. The trial measures scheduler continuity for a synthetic process mission only.

## Local cutover and recovery

Use a mission with two verified, stateless releases. Run from the activated Python environment.

~~~powershell
python -m buildstencil.cutover $db $mid A-2 B-2 --interval 15
~~~

The command replays each release, starts separate isolated containers and publishes a single loopback address. Only GET requests are forwarded. The baseline must pass a health check. The candidate must pass its own check before receiving traffic. Each forwarded request rechecks its release identity and eligibility. A failed candidate request returns 503 without retrying that request. The gateway checks the baseline again before restoring it. It stops if neither is safe and never automatically retries a rejected rollout. Stop with Ctrl+C. This preview does not change the observed recommendation.

The live regression test used two Docker HTTP fixtures. It read blue, then green from the same URL, induced a 500 on green, verified the gateway returned 503 and read blue again. This covers local read-only traffic. Production writes, database reconciliation, public routing and physical infrastructure failures need a separately approved deployment trial.

## Lessons from verified repairs

Studio missions with learn_from can reuse more than release counts. For each selected prior mission the organizer examines up to 32 recent checkpoints. A repair contributes only when its final release matches a currently verified digest on the selected runtime and has review approval. Known failure categories map to fixed planning guidance. Raw failure messages, project identifiers and source code are excluded. Counts describe what failed before a repair and cannot establish that a particular fix caused success. The original paired tests measured the earlier count-only approach. Use newly held-out problems to evaluate the additional guidance.
