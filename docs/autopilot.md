# Run one mission unattended

## Independent test design

Set `auto_challenge` to true in a Studio brief to generate a second suite before worktree dispatch. See the [print-shop example](examples/rolls.json). Use either this option or a supplied challenge. The writer receives the public requirements and original cases so it can avoid repeated requests. A separate auditor receives the problem, interface and proposed tests. It checks the answers without the writer's rationale or any candidate code. Both calls count against the mission budget. A rejected proposal holds the build for clarification.

The coordinator saves the benchmark and approved challenge together in SQLite under the active lease. It checks the checksum on reload and reuses the same cases for every candidate, repair and later iteration. Builders receive the interface and public example. Release ZIPs include the tests for replay, so use synthetic values only. The report's challenge_digest identifies the common suite.

With auto_recover enabled and three spare calls available above the planned minimum, a research role that fails response validation or raises an agent error can retry once. Each retry consumes a reservation. The original citation and task requirements remain in force. Unresolved errors pause the mission.

~~~powershell
python -m buildstencil.autopilot docs/examples/rolls.json artifacts/my-rolls --watch
~~~

## Start and resume

The [print-shop run](../artifacts/roll-run/report.json) paused on a research-agent error and was resumed manually. It used 16 of 22 calls. Both releases passed the same six generated cases. An independent dynamic program verified all six answers and both releases passed eight additional inputs. Run `python -m docs.examples.roll_check` to reproduce the [recorded comparison](examples/roll-results.json) from the archived releases. Research retries were added separately and exercised in regression tests. Use a new directory for live work.

Start in the project environment from the [operating guide](operating-guide.md). Use one private directory per problem. The following command can use the budget in the brief and stays in the foreground.

~~~powershell
python -m buildstencil.autopilot docs/examples/lift.json artifacts/my-lift --watch --rehearse
~~~

The [example](examples/lift.json) allows one candidate, 12 calls and three iterations. It requests exact stdin and stdout behavior. For competing alternatives set max_candidates_per_experiment to 2 and provide enough calls for both teams and reviewers. Use the [workshop brief](examples/queue.json) for a browser project.

- Omit --watch for one scheduler step. Repeat the same command after interruption. The original brief, deadline, reservations and mission identity persist. A changed brief is rejected in the same folder.
- Watch mode checks every 30 seconds for due work and new evidence. Polling alone does not spend model calls. The scheduler can pause for missing evidence, an active lease, unresolved failures, budget limits or lack of progress. Keep the process running to respond to new feedback while waiting.
- The coordinator uses autopilot.db in the specified folder. Run only one scheduler against it. After starting a mission, stop the watcher before connecting the authenticated service to that database. The service starts its own scheduler. Restart the watcher with --publish-only to export results while the service handles scheduling. Use the mission ID and revision from status.json.
- report.json lists costs, verified releases and the next action. A process mission can also produce deliverable.json. Verified software appears in a digest-named directory with release.zip and release.json. Older artifacts are historical. Check current status before use.
- The optional --rehearse flag runs a temporary local canary only after an eligible observed winner is recorded. Rehearsal receipts are keyed by release digest and mission revision. A failed rehearsal stops the command. Inspect the deployment before retrying. This command never switches production traffic or submits trial observations.
- The directory contains private inputs and Git history. Back it up securely. The supervisor does not restart itself after an operating system reboot.

For an independent check after construction, use the saved mission ID and the extra cases outside the brief.

The [live rehearsal](examples/lift-results.json) passed startup and all eight extra cases. Restarting the command preserved revision 3, the same release digest and the original seven model calls. No observed recommendation was recorded.

~~~powershell
$mid = (Get-Content artifacts/my-lift/status.json -Raw | ConvertFrom-Json).mission
python -m buildstencil.operations --db artifacts/my-lift/autopilot.db --mission $mid --challenge tests/qa/lift.json
~~~
