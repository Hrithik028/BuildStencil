# BuildStencil operating guide

The local service runs one persistent mission per problem. It accepts evidence, investigates alternatives, creates separate product Git histories, verifies prototypes, and records experiments. A recommendation requires a qualifying, signed observed comparison. The project is a technical preview.

## Run a demonstration

Use Python 3.11+, Git, Docker Desktop in Linux mode, and Chrome or Edge. The app builder uses Python 3.12 inside Docker. If neither system browser is installed, install Playwright Chromium with `python -m playwright install chromium`. Run the following from the repository root.

~~~powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
docker pull python:3.12-slim
& $python -m docs.examples.pilot
~~~

The demonstration creates new SQLite missions under `artifacts/pilot`. It runs study-group A and B from one base, reopens the store, submits scripted feedback and builds V2 from A. It also runs two recipe prototypes. The ZIPs and evidence files at the top of this directory are the latest exports. The service retains prior versions by mission ID. The labels, synthetic feedback and planned interventions in these examples are fixtures.

To manually compare the five reviewed templates, run `python -m docs.examples.preview`. Open the localhost addresses it prints. The server exits after 30 minutes or with Ctrl+C. The manual preview serves reviewed templates. To inspect an exact generated artifact, extract its ZIP, build the supplied Dockerfile in that folder and run it locally.

~~~powershell
docker build -t stencil-preview .
docker run --rm -p 127.0.0.1:8080:8000 stencil-preview
~~~

Open http://127.0.0.1:8080/. Keep unreviewed code isolated. The runtime is intended for local prototyping.

## Run your own problem

Use `codex login status` for live model-backed sessions. The service binds to localhost and requires a token. In PowerShell, start it in a background job so the same shell can send requests. If the default port is taken, specify another with `--port` and change the client URL.

~~~powershell
$python = (Resolve-Path '.\.venv\Scripts\python.exe').Path
$env:BUILDSTENCIL_TOKEN = & $python -c "import secrets; print(secrets.token_hex(32))"
$server = Start-Job -WorkingDirectory (Get-Location).Path -ScriptBlock {
    & $using:python -m buildstencil.service
}
$root = 'http://127.0.0.1:8000'
$headers = @{Authorization = "Bearer $env:BUILDSTENCIL_TOKEN"}
function Send-StencilRequest($Path, $Data) {
    Invoke-RestMethod "$root$Path" -Headers $headers -Method Post -ContentType 'application/json' -Body ($Data | ConvertTo-Json -Depth 20)
}
Invoke-RestMethod "$root/healthz"
~~~

Wait for a healthy response before submitting. A new mission is idle until scheduled. Choose the profile deliberately.

| Profile | Action when scheduled |
| --- | --- |
| `research` | Default. Analyze supplied evidence using local rules and record proposed alternatives. |
| `discovery` | Produce a private plan from the problem. Add `audit = $true` for a separate evidence review. Uses one or two model calls on changed inputs. |
| `studio` | Plan specialist teams and build a web app or HTTP API with project-specific checks. See [setup and limits](studio.md). |
| `adaptive` | [Select a deliverable and team](strategy.md) within the budget. Web builds use live Codex sessions and can use Python, Node.js or Flask. [Prepare the chosen runtime](deployments.md#runtime-preparation) first. |
| `study` or `cook` | Build the corresponding offline fixtures with scoped workers, independent checks and a template integrity review. |
| `codex` | Send the brief, permitted source passages and scoped tasks to separate Codex sessions. Generate competing text apps with a web interface and independent model review. This consumes account usage. |

The legacy `codex` profile uses standard-library Python. Both `codex` and `adaptive` support text apps with `POST /solve` and a browser form. The studio profile can choose its own local GET and POST routes. Keep private or sensitive inputs out of demo missions. Public search is off by default. To enable bounded Wikipedia search, pass both `research_mode = 'provided_and_public'` and a separate authorized `public_query` at creation. For additional providers see [research inputs](studio.md#research-inputs). Model-backed profiles share evidence with their model sessions.

~~~powershell
$m = Send-StencilRequest '/missions' @{
    request_id = [guid]::NewGuid().ToString()
    profile = 'codex'
    problem = 'Remove duplicate titles from a pasted reading list. Ignore surrounding whitespace and case. Keep first spelling and order.'
    max_agent_calls = 24
    max_parallel_agents = 2
    max_iterations = 5
    timebox_hours = 48
}
$note = Send-StencilRequest "$($m.url)/feedback" @{
    request_id = 'first-note'
    expected_revision = $m.revision
    source = 'synthetic'
    text = 'I currently scan the whole list and would like to inspect dropped lines before copying the result.'
}
$start = Send-StencilRequest "$($m.url)/actions" @{
    request_id = 'run'
    expected_revision = $note.revision
    action = 'schedule'
}
$state = Invoke-RestMethod "$root$($m.url)" -Headers $headers
$state.schedule
Invoke-RestMethod "$root$($m.url)/hypotheses" -Headers $headers
$report = Invoke-RestMethod "$root$($m.url)/report" -Headers $headers
$report.releases
~~~

Refresh the status and report when work reaches a checkpoint. `/timeline?after=0` returns up to 20 private events per page. Use `next_after` until null. The timeline includes source material and trial records. Share only the sanitized report after reviewing it.

Use a unique request ID per mutation and the latest revision. Retrying with the identical key and body returns the original receipt. A conflicting change returns 409. During a leased build, wait for the checkpoint or pause before changing its evidence. Send `pause`, `resume`, `cancel` or `withdraw` through the actions endpoint with a reason. Withdrawal clears the recommendation. The mission uses elapsed UTC time even while paused. A stopped service does no work. An expired in-flight lease pauses for inspection. Restart an interrupted step only after checking the timeline and managed product refs under the database's sibling `products` directory.

An idle mission wakes on new feedback. Public research may refresh at the configured cadence. Research-only results and missing evidence can end a step without a build. The study fixture requires `candidate = 'V1'` and `decision = 'test_partial_attendance'` in feedback to test V2 explicitly. Legacy Codex experiments branch from their managed base. Adaptive follow-ups can reuse each alternative’s verified parent and replay its checks. Read [the evaluation rules](adaptive-results.md#continuous-evaluation) before interpreting a result.

Stop the local background service after its current checkpoint with `Stop-Job -Job $server`. Use one service process per database. Call limits and disk reservations constrain dispatch. They are estimates of resource use, not a dollar billing cap or a hard filesystem quota.

## Verify and compare

For the study-group pilot, use the [field kit](../fieldkit/README.md) to register the reviewed task digest, randomize assignments, serve verified releases in Docker and review each observation. The observer adapter checks the task digest in the registration event before signing. Use the original mission database with the matching ZIPs. A clean handoff includes the releases and excludes private databases. To create a fresh study mission, follow the study fixture setup and keep the resulting archives alongside that mission.

1. Download a verified version from the report's relative `url` using the same bearer token. Confirm SHA-256 against `digest`. A suspended version is unavailable.
2. For HTTP replay use `python -m buildstencil.replay V1.zip`. For HTTP plus browser replay use `python -m buildstencil.replay V1.zip --evidence V1.json` with the trusted companion file in the pilot export. Both repeat the isolated build without a model. Inspect report output for the measured behavior.
3. Freeze a comparison with `POST /missions/{id}/experiments`. Include `request_id`, `expected_revision`, `control_instructions` and `policy`. Policy fields are `protocol_id`, `source`, `control`, `methods` (method to version), `answers` (case ID to acceptable answer list), `required_successes`, `seconds_per_success` and `minimum_gain`. Freeze actual predicates and cases before exposure. Avoid using development holdouts as field trials.
4. POST `participants` to `/missions/{id}/experiments/{protocol_id}/lock` with the mutation fields. Supply one unique pseudonymous reference per method and case. Save the randomized allocation, `bindings` and `lock_digest`.
5. Submit an assigned `trial` to `.../trials` with the current revision. Use `artifact_ref` from the method's locked binding. The [pilot protocol](pilot-protocol.md) describes the observation. The API uses the generic boolean `violation` for false unanimity or another frozen guardrail. A withdrawal or interruption can include a fresh `replacement_ref`. Corrections need `supersedes` and `reason`.
6. GET `.../results` to recompute from the ledger. The [demonstration](examples/pilot.py) exercises all steps locally. Synthetic records never authorize promotion.

Observed trials need an independently held signing secret of at least 32 characters configured as `BUILDSTENCIL_OBSERVER_KEY` before server launch, different from the service token. Use only approved consenting observations. An authorized collector sets `observer` to `local`, adds a pseudonymous `consent_ref`, uses a timezone-aware timestamp after lock and signs the exact payload with `buildstencil.trials.sign_observation(secret, mid, lock_digest, body)`. Send the returned hex value as `signature`. The secret stays out of HTTP requests. Signing authenticates the collector. It cannot establish consent or verify the participant's identity independently.

## Reproduce technical checks

~~~powershell
$env:BUILDSTENCIL_LIVE_SMOKE = '1'
& $python -m pytest -q
& $python -m tests.qa.organizer
& $python -m tests.qa.researcher
& $python -m tests.qa.cook
~~~

The QA scripts use local browsers and generate simulated evidence under `artifacts/qa`. The additional `tests.qa.portable` command requires the seven exported ZIPs and JSON companions from this run in `artifacts/pilot` and `artifacts/live-smoke`. It copies the runtime into a clean directory and replays each package. Pilot and QA scripts may replace prior exports. Keep copies of any run you wish to compare.
