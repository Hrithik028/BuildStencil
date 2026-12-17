# Studio operations

Follow [Studio setup](studio.md). Use a private working database. The sample archives and checks below contain synthetic inputs.

## Build a Python tool

~~~powershell
python -m docs.examples.adaptive --input docs/examples/durations.json
python -m docs.examples.adaptive --input docs/examples/durations.json --live
~~~

The first command previews the mission. The second spends model calls. Use `kind` set to `cli` for exact stdin/stdout or `library` for a Python module with `transform(text) -> str`. Supply two to eight distinct text input/output pairs under `examples`, including whitespace. Only the first is a public check during construction. The project uses Python standard library code in `project/tool.py`. Studio reserves `app.py` to run the tool under the existing isolated API verifier. Reports therefore show API checks. Each example starts a fresh subprocess, with 1.5 seconds and 8192 output bytes available. The JSON check size limit is 4096 characters.

The [duration mission](../artifacts/adaptive/136f88168051/report.json) used seven calls and verified four cases plus startup. To run that [release](../artifacts/adaptive/136f88168051/A-2.zip) in a fresh folder from the repository root, use PowerShell.

~~~powershell
Expand-Archive artifacts/adaptive/136f88168051/A-2.zip artifacts/duration-demo
docker build --network none -t stencil-duration-demo artifacts/duration-demo
"30:15","42:50" | docker run --rm -i --network none --read-only --cap-drop ALL --memory 128m --pids-limit 32 stencil-duration-demo python -B tool.py
~~~

Expected output is `1:13:05`.

## Challenge and assess releases

Set $db to the path of your local workshop missions.db and $mid to its mission ID. Each live run generates new identifiers.

~~~powershell
python -m buildstencil.operations --db $db --mission $mid --challenge docs/examples/desk-challenge.json
python -m buildstencil.operations --db $db --mission $mid
~~~

The first command runs the same ordered requests in fresh containers for every eligible release. Both [workshop versions](../artifacts/desk-challenge.json) passed eight additional checks plus startup, including rejection of a duplicate waiting guest and preservation of queue order. This technical tie leaves the recommendation unchanged.

The second command returns the same assessment as authenticated GET /missions/{id}/assessment. It considers the latest observed comparison, excludes synthetic comparisons and flags missing evidence or guardrail violations. A recommendation requires the stored selection and frozen winner digest to match an eligible release. Follow the [participant protocol](pilot-protocol.md) for observed data. No human observations were used here.

For a new mission in the same database, optionally supply `learn_from` with up to twelve distinct prior mission IDs. The planner gets aggregate verified and recommended release counts per kind and runtime. Tool transports count as API projects. These counts describe the selected history and do not establish a causal advantage.

## Stage offline

For the inventory mission use its own $db and $mid. Use a new output path. Omitting --mode preview requires an eligible recommendation. Both modes replay the release and reject an observed guardrail breach.

~~~powershell
python -m buildstencil.operations --db $db --mission $mid --stage stock.zip --version A-2 --mode preview
Expand-Archive stock.zip stock
docker compose -f stock/compose.yaml up -d --build --wait
docker compose -f stock/compose.yaml exec -T app python -I -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/version').read())"
docker compose -f stock/compose.yaml down
~~~

The [tested inventory preview](../artifacts/stock-offline.zip) includes source, Dockerfile, Compose, release metadata and checksums. It runs read-only with networking disabled. Use Docker exec inside the container. The smoke test returned version 1 and combined quantities 8 and 3 for differently cased ABC codes into 11. This package has no public endpoint or persistent storage.

## Measure scheduler endurance

~~~powershell
python -m buildstencil.endurance artifacts/week-demo --watch
~~~

Use a dedicated directory and one watcher. Keep the computer awake and the drive connected. Restart with the same directory after an interruption. Inspect progress.json for status and due time. Each six-hour slot reopens the scheduler on a synthetic handover mission. Passing requires 29 checkpoints over seven days, no missing slots, no gap over six hours and ten minutes, and zero model calls. The accelerated fixture passed and the deliberately skipped checkpoint failed coverage. The first wall-clock trial missed a slot. The second run exceeded the gap limit. Follow the [scheduled trial](continuity.md) for current results. Inspect missed_slots and coverage_intact in addition to the final status. This exercise measures scheduler continuity only.
