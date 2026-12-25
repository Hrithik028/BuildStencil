# BuildStencil

Start with the [execution plan](docs/buildstencil-plan.md) and [detailed autonomy milestones](docs/autonomy-roadmap.md). The [engineering ledger](docs/implementation-backlog.md) separates verified capabilities from open trials. Run the [staged emulation lab](docs/emulation-lab.md) to rehearse the remaining acceptance gates.

See [continuity and recovery checks](docs/continuity.md) for the Windows endurance task, live local rollback drill and opt-in repair history.

Start or resume an [unattended mission](docs/autopilot.md) with `python -m buildstencil.autopilot docs/examples/lift.json artifacts/my-lift --watch --rehearse`. This live example can spend up to 12 model calls.

Try the [Android carton calculator](artifacts/cartons.apk) or follow the [mobile and rollout guide](docs/mobile-and-rollout.md) to package an offline web release, migrate a SQLite database or rehearse a deployment.

The [storage and recovery guide](docs/storage-and-recovery.md) covers SQLite apps, cross-drive restore, native desktop tools and opt-in web research. See the [second paired build](docs/room-trial.md) for results on an unseen booking problem.

**BuildStencil investigates a problem, builds competing prototypes in independent Git worktrees and compares the results.** A local coordinator stores evidence and decisions in SQLite. Docker and browser checks establish which versions work. A separate trial ledger evaluates whether a version helps people.

**Technical preview.** Start with the [operating guide](docs/operating-guide.md) and [pilot results](docs/pilot-results.md). The service supports scheduled research, offline examples, live Codex text-app experiments, artifact replay and signed observer records. The local scheduler passed its overnight recovery test on 15 December 2026. It resumed once after 13 hours and 35 minutes offline. Continuous uptime and human benefit remain unmeasured. Existing v0.4 project and router jobs remain available.

See the [execution plan](docs/buildstencil-plan.md), [engineering roadmap](docs/implementation-backlog.md) and [pilot protocol](docs/pilot-protocol.md).

Use [Studio operations](docs/operations.md) to build a Python tool, compare releases on fresh cases, assess evidence, stage an offline preview or run the week-long scheduler trial.

See [bounded autonomy](docs/autonomy.md) for restart recovery, specialist handoffs, persistent jobs, observed deployment and paired builds. The [benchmark](docs/benchmark.md) records failures as well as successes.

The [field kit](fieldkit/README.md) runs the released V1 and B1 apps in Docker alongside the manual control, scores a synthetic browser comparison and checks the saved decision after reopening SQLite. It also provides separate supervised enrollment, observer review and overnight verification commands. Both automated comparisons retained the control. The overnight receipt covers the earlier M6 scheduler.

## Start with a problem

The new [discovery and studio guide](docs/studio.md) covers structured problem analysis, independent review, public research inputs and project-specific teams. The [validation report](docs/studio-results.md) compares 20 unfamiliar briefs and includes a live check-in desk experiment and an inventory API extension.

After [setup](docs/operating-guide.md), these commands preview the two project plans without starting any workers. Add `--live` to the command for a chosen brief to use signed-in Codex sessions and Docker. The API example has no supplied test contract.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m docs.examples.adaptive --input docs/examples/queue.json
& $python -m docs.examples.adaptive --input docs/examples/stock-api.json
~~~

## Try an adaptive mission

The [adaptive profile](docs/strategy.md) selects an investigation, a printable process or a web experiment. It chooses roles and a runtime within a budget. Web experiments support stateless text apps using Python, Flask or Node.js. Native apps, hardware control, arbitrary integrations and public hosting are outside this preview.

After [setup](docs/operating-guide.md), run the first command to inspect a plan without spending model calls. To build your own versions, copy and edit [workshop.json](docs/examples/workshop.json), prepare your chosen runtime and add `--input path/to/brief.json --live`. Live builds use your signed-in Codex account. Schedule longer experiments through the service.

~~~powershell
.\.venv\Scripts\python.exe -m docs.examples.adaptive
.\.venv\Scripts\python.exe -m buildstencil.containers --prepare node
~~~

Read the [workshop results and replay instructions](docs/adaptive-results.md) and [local deployment guide](docs/deployments.md). Both generated apps solved 42/42 additional cases, with no human winner established. The M12 local suite passed 230 tests and 23 subtests.

## Try the M1 mission demo

The manual mission preview stores a problem, feedback and competing hypotheses in SQLite. It compares synthetic trial records against the current method and replays the decision after a restart. Run this from the repository root with Python 3.11 or later. No model login, Docker, network or live participants are needed.

~~~powershell
python -m docs.examples.mission
~~~

The [demo](docs/examples/mission.py) uses a temporary database and deletes it on exit. It replays A, B and an unknown outcome, with three iterations despite retrying each request. Synthetic winners never become live recommendations. For persistent history use the service below. To build all five offline variants run `python -m docs.examples.pilot` after following the [setup instructions](docs/operating-guide.md).

## Run the local service

From the repository root, install the Python requirements and sign into the [Codex CLI](https://developers.openai.com/codex/cli). The service starts a fresh Codex session for each agent call.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
codex login status
$env:BUILDSTENCIL_TOKEN = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
.\.venv\Scripts\python.exe -m buildstencil.service
```

Use `.venv/bin/python` on macOS or Linux and export the token in the shell that launches the service. The default listener is `http://127.0.0.1:8000`. Use `--port` to change the port and `--db` to choose the SQLite file. Run one service process per database file. Use the prototype on a trusted local machine.

### Manual mission API

The mission endpoints use the same bearer token as jobs. Codex login is needed for model-backed jobs and the live Codex profile. Send JSON bodies up to 128 KiB. Keep each mutation's `request_id` stable across retries. Use a new ID for a new action. A reused ID with different content or a stale `expected_revision` returns HTTP 409.

| Endpoint | Behavior |
| --- | --- |
| `POST /missions` | Send `request_id`, `problem` and optional [limits](docs/buildstencil-plan.md#6-time-resources-and-intervention). Returns the URL, revision and effective limits. |
| `GET /missions/{id}` | Inspect the problem, version, remaining iterations, candidates and last comparison. |
| `POST /missions/{id}/feedback` | Send `request_id`, `expected_revision`, `source`, `text` and an optional `candidate`. Records the note for review. |
| `POST /missions/{id}/advance` | Send `request_id`, `expected_revision` and a complete synthetic `snapshot`. One successful advance consumes one iteration. |
| `GET /missions/{id}/timeline?after=0` | Read up to 20 events, including inputs and saved results. Use `next_after` for the next page until it is null. |

With the service running, run the following in a shell with the same token and the project root as its working directory.

~~~powershell
$root = 'http://127.0.0.1:8000'
$headers = @{ Authorization = "Bearer $env:BUILDSTENCIL_TOKEN" }
$body = @{ request_id = [guid]::NewGuid().ToString(); problem = 'Compare complete study group replies in chat.' }
$mission = Invoke-RestMethod "$root/missions" -Method Post -Headers $headers -ContentType 'application/json' -Body ($body | ConvertTo-Json)
$url = $root + $mission.url
$snapshot = python -c "import json; from docs.examples.mission import snapshot; print(json.dumps(snapshot('base')))" | ConvertFrom-Json
$step = @{ request_id = 'first-comparison'; expected_revision = $mission.revision; snapshot = $snapshot }
$reply = Invoke-RestMethod "$url/advance" -Method Post -Headers $headers -ContentType 'application/json' -Body ($step | ConvertTo-Json -Depth 12)
$reply.result
Invoke-RestMethod "$url/timeline" -Headers $headers
~~~

The first accepted manual snapshot freezes its policy and hypotheses. Give changed rules, answers, predictions or artifact versions a new `protocol_id` in both policy and trials. The manual advance route accepts only synthetic comparisons. Use the [trial ledger](docs/operating-guide.md#verify-and-compare) for signed observations.

### Job API

| Endpoint | Behavior |
| --- | --- |
| `GET /healthz` | Returns the local service's worker health. |
| `POST /jobs` | Accepts a JSON object with a `request` string. Use `"kind": "project"` for a new application. Returns HTTP 202 with an ID and a relative status URL. |
| `GET /jobs/{id}` | Returns job state and the final evidence when available. |
| `GET /jobs/{id}/artifact` | Downloads the verified ZIP for a ready job. |
| `GET /jobs/{id}/verification` | Reruns the checks against a ready job's saved artifact. |

Job endpoints require the same `Authorization: Bearer <token>` header.

### Build a new application

Start the Docker Linux engine and load the verifier's runtime image.

```powershell
docker pull python:3.12-slim
```

Submit an application brief as a project job. For example, this brief asks for a chatbot with an offline demo and an optional model provider.

```json
{
  "kind": "project",
  "request": "Build an original Grok-style chatbot API named Orbit. POST /chat accepts a non-empty message and returns a witty reply. Reject missing messages with HTTP 400. Provide an offline demo and an optional chat-completions endpoint configured at deployment."
}
```

Project jobs currently target Python 3.12 standard-library HTTP applications. Apps expose `GET /healthz` and run from `app.py`. The builder can generate several source files, including HTML, JavaScript, and CSS. The verifier supports GET and POST probes with status, text, and JSON assertions. The Linux Docker runner tests the built image using a separate probe container. The verification network provides loopback access to the candidate, and projects can use offline modes to demonstrate integrations that need external services after deployment.

A ready ZIP contains the source, a Dockerfile, and the plan, checks, and review in `report.json`. Extract it and start the application on a local port.

```powershell
docker build -t buildstencil-demo .
docker run --rm -p 127.0.0.1:8080:8000 buildstencil-demo
```

Use the `verification_url` or `python -m buildstencil.replay <project.zip>` to rebuild the image and repeat the saved checks without a model call. Configure any provider key on the deployed application.

### Try the operations router

Submit the following request body to run the original router demo:

```json
{
  "request": "Route billing requests to Finance and access requests to IT. Send requests with a missing or unrecognized category to manual review."
}
```

Poll the returned URL until the job reaches `ready`, `needs_input`, or `failed`. The `ready` state includes a download URL. The ZIP contains the runnable router module, a unified patch against the baseline, the fixed contract, independently authored examples, and per-attempt verification and review results.

### Add payroll routing and replay the result

Submit a second job with the ID of the ready first-routing job in `base_job_id`.

```json
{
  "request": "Route payroll requests to People Operations. Preserve the existing routing and manual-review behavior.",
  "base_job_id": "<ready first-routing job ID>"
}
```

The worker rechecks the baseline ZIP, inherits its original ten examples, and adds two payroll examples. The follow-up ZIP also contains `baseline.py`. Its patch applies to `router.py` from the first job.

Use the follow-up job's `verification_url` to rerun the checks through the service, or download its ZIP and verify it with the service stopped.

```powershell
.\.venv\Scripts\python.exe -m buildstencil.replay .\payroll.zip
```

Replay checks that the saved module matches the validated proposal and that the patch matches the saved change. It then reruns the archived examples and compares the actual outcomes with the approved report.

## Run the v0.1 demo

From the repository root, install the test dependency in a Python virtual environment and run the verifier:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m buildstencil
```

On macOS or Linux, use `.venv/bin/python` for the last two commands.

Pytest runs the same ten examples against each of the three local router fixtures. The baseline passes six examples, the correct candidate passes all ten, and the deliberately faulty candidate passes eight. Pytest shows the six expected failures. The demo command exits successfully when it observes that exact pattern.

Open `artifacts/v0.1/report.md` for side-by-side comparisons and `artifacts/v0.1/results.json` for the individual results. Use `--output-dir <path>` to write the reports elsewhere. The [approved contract](demo/contract.json) defines the behavior, and the [independent examples](demo/independent_examples.json) exercise the same rules with different inputs.

## What a router demo run looks like

Suppose an operations team asks for this change:

> Route billing requests to Finance and access requests to IT. Send requests with a missing or unrecognized category to manual review.

1. **Plan.** The planner checks whether the request is covered by the existing operations router contract. An ambiguous or out-of-scope request returns `needs_input` with an explanation.
2. **Build.** The builder proposes a routing table. BuildStencil validates the destination identifiers and renders the router from a fixed Python template.
3. **Verify.** The verifier runs the contract and independent examples against the rendered module. Failed checks become feedback for a fresh builder session.
4. **Review.** A separate reviewer session receives the proposal and the verifier's actual results. Its approval is required to package the change. Rejected proposals can be rebuilt within the same three-attempt limit.
5. **Deliver.** A ready job returns the patch, runnable module, and evidence together. Agent errors or exhausted attempts return a failed job with the evidence collected so far.

### Acceptance criteria for the first demo

The router accepts a request object and returns a destination identifier. Its starting implementation returns `manual_review` for every request.

| Rule | Example request | Expected destination |
| --- | --- | --- |
| R1 · Route billing to Finance | `{"category":"billing"}` | `finance` |
| R2 · Route access to IT | `{"category":"access"}` | `it` |
| R3 · Ignore case and surrounding spaces | `{"category":" Billing "}` | `finance` |
| R4 · Send an unknown category to manual review | `{"category":"facilities"}` | `manual_review` |
| R5 · Send a missing or blank category to manual review | `{}`, `{"category":null}`, `{"category":""}`, `{"category":"   "}` | `manual_review` |

The baseline already satisfies R4 and R5. If a candidate adds both requested routes but accidentally sends unknown categories to Finance, its report should show that R1 and R2 improved while R4 regressed. The reviewer can then inspect the fallback branch in the patch.

## Versions

### v0.4 — Build new projects from open-ended briefs

The planner derives HTTP checks from the brief. The builder proposes a project, Docker builds and starts its deployment image, and an independent harness probes the application. A separate reviewer checks the generated source and verification evidence before BuildStencil releases the ZIP.

### v0.1 — Prove the verifier

The verifier checks whether a router change satisfies an agreed requirement. The demo uses a hand-authored contract and known implementations so every expected result can be checked by inspection.

- Define the router interface as `route_request(request) -> str`. Use the [baseline fixture](demo/router_baseline.py) as the comparison point.
- Represent each business rule with a stable ID, a description, and one or more examples containing an input request and an expected destination.
- Run the baseline, a correct fixture, and a deliberately faulty fixture through the same parameterized pytest suite. Save results per example so a null-input failure can be distinguished from a blank-string failure under R5.
- Produce a readable comparison showing the rule, input, expected destination, and observed outcome.

**Version milestone:** The correct fixture passes the agreed scenarios. The faulty fixture routes known categories correctly but sends `facilities` to Finance, and the verifier identifies R4 as the regression.

### v0.2 — Run independent agents as a service

The local HTTP service accepts jobs, runs the separate sessions in a background worker, and persists their terminal results. The builder works within the operations router template and the verifier owns the success criteria.

**Version milestone.** Submit the router request over HTTP and download a verified artifact when the independent tests and reviewer agree. A failed job returns evidence for diagnosis.

### v0.3 — Verify follow-up changes and replay a run

Use the verified router from the first job as the starting point for a second request:

> Route payroll requests to People Operations. Preserve the existing routing and manual-review behavior.

- Carry forward R1–R5 and add R6 for payroll. Both `"payroll"` and `" PAYROLL "` must resolve to `people_ops`.
- The integration test rejects a candidate that adds payroll while breaking access routing. The retry receives the exact inherited checks that failed.
- Replay returns fresh results from the saved contract and module without invoking the agents or changing the original job.

**Version milestone:** A reviewer can see whether the payroll change preserves the earlier contract and reproduce a recorded result from the saved change.

## How to read the verification evidence

The v0.1 [demo report](#run-the-v01-demo) shows the baseline alongside each candidate. A regression entry shows exactly how the result changed:

| Criterion | Input | Expected | Baseline | Candidate | Result |
| --- | --- | --- | --- | --- | --- |
| R4 · Unknown category | `{"category":"facilities"}` | `manual_review` | `manual_review` | `finance` | Regression |

The job report retains each candidate's inputs, expected and actual outputs, and review decision. If an earlier attempt sent `facilities` to Finance, that failed check stays in the report after a corrected attempt succeeds.
