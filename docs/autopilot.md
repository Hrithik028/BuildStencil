# Run one mission unattended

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
