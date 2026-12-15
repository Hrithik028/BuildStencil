# Adaptive mission intake and task selection

Choose the `adaptive` profile when the desired outcome is known but the implementation may change. The existing `research`, `study`, `cook` and `codex` profiles keep their original intake. A new request without a profile still uses `research`.

## Run a non-software mission

Start the [local service](../README.md#run-the-local-service). In another PowerShell window with the same token, submit and schedule the following example. This uses local evidence only. It needs no Docker engine or model login.

~~~powershell
$root = 'http://127.0.0.1:8000'
$headers = @{ Authorization = "Bearer $env:BUILDSTENCIL_TOKEN" }
$brief = @{
    request_id = [guid]::NewGuid().ToString()
    profile = 'adaptive'
    problem = 'Volunteers lose track of unfinished work at shift changes.'
    objective = 'Ensure that each pending item has a responsible person.'
    audience = 'The incoming and outgoing shift leads'
    success_metric = 'All pending items have an owner within five minutes.'
    deliverable = 'process'
    constraints = @('Use paper. No accounts.')
    evidence = @('Two shifts left a task without an owner.', 'One task appeared twice.')
    budget = @{ timebox_hours = 24; max_iterations = 2 }
}
$mission = Invoke-RestMethod "$root/missions" -Method Post -Headers $headers -ContentType 'application/json' -Body ($brief | ConvertTo-Json -Depth 8)
$url = $root + $mission.url
$action = @{ request_id = [guid]::NewGuid().ToString(); expected_revision = $mission.revision; action = 'schedule' }
Invoke-RestMethod "$url/actions" -Method Post -Headers $headers -ContentType 'application/json' -Body ($action | ConvertTo-Json)
~~~

Inspect the result once the scheduler has recorded its first checkpoint.

~~~powershell
$events = (Invoke-RestMethod "$url/timeline" -Headers $headers).events
$details = ($events | Where-Object operation -eq 'checkpoint' | Select-Object -Last 1).response.details
$details.strategy
$details.deliverable.markdown
~~~

For a longer history, follow `next_after` to the last page of the timeline. The example produces a printable handover procedure with duplicate checks, a sign-off prompt, a record template and an empty comparison table. Try it on a second comparable shift. Record timing and missed items for both methods. The draft is a proposed intervention. Generating it establishes no improvement.

Keep the owner timeline private. The generated guide includes the owner's goal, audience, constraints and measure. It omits raw notes. Its structured checkpoints reference the matching current evidence IDs for inspection. Failed, stale and duplicate sources do not count. Without evidence the guide has status `needs_evidence` and starts with a workflow observation exercise.

## Structured inputs

`problem` and a unique `request_id` are required. All additional fields below are optional for the adaptive profile.

| Field | Accepted values | Effect |
| --- | --- | --- |
| `objective` | Text up to 4,096 characters | Defaults to the original problem. Sets the desired change. |
| `audience`, `success_metric` | Text up to 1,024 characters each | Guide task selection and evaluation. The metric is descriptive. A field experiment still requires its own scoring policy. |
| `deliverable` | `auto`, `investigation`, `process`, `web` | Explicitly choose the intended output or let the coordinator route it. |
| `runtime` | `auto`, `python`, `node`, `flask` | Select the application runtime. Only applies to a web experiment. |
| `skills` | Up to 16 labels of 100 characters each | Indicate technology preferences and specialist needs. They cannot install software, activate tools or expand permissions. |
| `evidence` | Up to 16 nonempty strings of 2,000 characters each | Add supplied research notes. Use anonymized summaries. A model-backed web mission can pass these to research sessions. |
| `constraints` | List of nonempty text requirements | Record exclusions and technology constraints for both arms. |
| `budget` | Object of positive integer mission limits | Supports `timebox_hours`, `cadence_hours`, `max_iterations`, `max_candidates_per_experiment`, `max_agent_calls` and `max_parallel_agents`. The same limit cannot appear twice. Top-level limits remain supported. |
| `benchmark` | Two to seven distinct input and expected result objects | Provide a shared technical contract for the text app. Omit the field to request a planner-generated benchmark. |

Public retrieval remains opt-in using `research_mode` set to `provided_and_public` and a separately authorized `public_query`. The default is `provided_only`. A public passage cannot authorize a different runtime or expand a budget.

## Web mission example

Use this JSON with `POST /missions` and schedule it through the same action endpoint. The web path requires a configured builder, the chosen verification runtime and the browser runner.

~~~json
{
  "request_id": "word-order-01",
  "profile": "adaptive",
  "problem": "Students manually alphabetize short lists of words.",
  "objective": "Sort one lowercase word per line in ascending alphabetical order. Retain duplicates.",
  "audience": "Students using keyboards and screen readers",
  "success_metric": "Correct order and no missing words on every supplied example",
  "deliverable": "web",
  "runtime": "auto",
  "skills": ["JavaScript", "accessibility"],
  "constraints": ["No external packages"],
  "evidence": ["On the last exercise a repeated word disappeared during manual sorting."],
  "benchmark": [
    {"input": "zebra\nape", "result": "ape\nzebra"},
    {"input": "owl\ncat\ncat", "result": "cat\ncat\nowl"},
    {"input": "bat\nape\nzebra", "result": "ape\nbat\nzebra"}
  ],
  "budget": {"max_agent_calls": 20, "max_parallel_agents": 2}
}
~~~

The skill preference selects Node.js with CommonJS. The interface specialist checks keyboard navigation. The candidate teams share an evaluation contract while owning separate files and histories. In production choose new held-out examples instead of these public examples.

## How the decision is made

1. The coordinator resolves the stated deliverable, objective and hard constraints. Automatic routing uses English cues. Broad, ambiguous problems start with investigation. Requests for a checklist or manual procedure can produce the printable guide. Unsupported native, hardware or incompatible stack requirements return a limitation. Use an explicit deliverable for ambiguous phrasing or other languages.
2. A web experiment uses a narrowly scoped browser interface and a stateless text transformation. The shared endpoint is `POST /solve`. This path does not provision databases, external integrations or native apps. If the research does not justify a build, the strategy returns to investigation.
3. Runtime requirements take precedence over skill preferences. Flask requires the prepared Flask runtime. With no preference, the ordinary Python standard library is the default. Incompatible choices stop the build.
4. Each first pass reserves three research calls, one shared challenge planner, one spare and one reviewer per candidate. Each assigned task adds one call. These are conservative upper estimates for a fresh round. A supplied contract can avoid the challenge-planner call. The scheduler enforces the remaining budget at dispatch.
5. The scheduler can fund at most two alternatives. Fewer than seven calls yields investigation. Seven to eight supports a single full-stack assignment. Nine supports two compact full-stack assignments, eleven splits each arm into backend and interface, and thirteen separates logic, interface and HTTP integration. If requested, dedicated accessibility and privacy passes can raise this to seventeen. Smaller plans fold these checks into existing assignments.
6. Each arm uses its own file scope. Python and Flask use `logic.py`, `app.py` and `index.html`. Node uses `logic.js`, `app.js` and `index.html`. A second writer for the same file waits for the first writer's commit. Numeric and structured-data requirements change the logic assignment. Technical success alone cannot select a live recommendation.

Run the focused suite with `python -m pytest -q tests/test_strategy.py`. It verifies durable intake, runtime conflicts, budget boundaries, candidate graphs, evidence filtering and a complete local process checkpoint.
