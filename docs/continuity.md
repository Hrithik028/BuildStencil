# Continuity and recovery checks

## Windows endurance run

The first trial missed a slot. Its replacement stopped after the first checkpoint and later recorded a gap of 36,447 seconds. Both runs are ineligible to pass. A successful catch-up cannot repair an earlier gap.

The December 18 run uses Task Scheduler under the current user's limited interactive account. The first scheduled invocation succeeded at 01:28 Sydney time. It rechecked the initial slot without counting it twice. The final scheduled sample is due December 25 at 01:28 Sydney time. Keep Windows awake, signed in and connected to power with the project drive mounted. This job has no wake permission or stored credentials. Its trigger expires after the week. Windows is configured to delete the expired task after one hour. The progress file remains on disk.

~~~powershell
Get-ScheduledTaskInfo -TaskName BuildStencil-Endurance-20261218-012559
Get-Content artifacts/week-20261218-012559/progress.json
~~~

To start a separate trial run `& .\scripts\endurance.ps1` from the repository root. Each invocation registers a new task and creates a new private directory. Passing requires 29 distinct checkpoints including both endpoints, maximum gap 22,200 seconds and zero model calls. The trial measures scheduler continuity for a synthetic process mission only. The most recent progress file can become stale if the host is offline. Check sampled and the actual task history before interpreting it.

## Local cutover and recovery

Use a mission with two verified, stateless releases. Run from the activated Python environment.

~~~powershell
python -m buildstencil.cutover $db $mid A-2 B-2 --interval 15
~~~

The command replays each release, starts separate isolated containers and publishes a single loopback address. Only GET requests are forwarded. The baseline must pass a health check. The candidate must pass its own check before receiving traffic. Each forwarded request rechecks its release identity and eligibility. A failed candidate request returns 503 without retrying that request. The gateway checks the baseline again before restoring it. It stops if neither is safe and never automatically retries a rejected rollout. Stop with Ctrl+C. This preview does not change the observed recommendation.

The live regression test used two Docker HTTP fixtures. It read blue, then green from the same URL, induced a 500 on green, verified the gateway returned 503 and read blue again. This covers local read-only traffic. Production writes, database reconciliation, public routing and physical infrastructure failures need a separately approved deployment trial.

## Lessons from verified repairs

Studio missions with learn_from can reuse more than release counts. For each selected prior mission the organizer examines up to 32 recent checkpoints. A repair contributes only when its final release matches a currently verified digest on the selected runtime and has review approval. Known failure categories map to fixed planning guidance. Raw failure messages, project identifiers and source code are excluded. Counts describe what failed before a repair and cannot establish that a particular fix caused success. The original paired tests measured the earlier count-only approach. Use newly held-out problems to evaluate the additional guidance.
