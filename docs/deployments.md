# Monitored local deployments

BuildStencil runs one selected release behind a temporary loopback address. The monitored process owns the address and stops serving when it exits. This is a single-machine preview facility. No hosting account, DNS record, public service, external customer traffic or billing is configured.

## Start a monitored preview

Use the same database that produced the release. Substitute the mission ID and version from its report. The default service database may differ from the example database. Use a local Docker Linux engine, Chrome or Edge, Playwright and the project's Python environment.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m buildstencil.containers --prepare python node flask
& $python -m buildstencil.deployments run --db $db --mission $mid --version $version --mode preview --interval 10
~~~

Preparing only the required runtime is sufficient. The command prints a deployment ID, then prints the address after the first successful health check. Open the printed loopback URL. Use `--port 8090` for a fixed port. If the port is omitted the OS selects it. With `--samples 3` the gateway closes after three successful checks. Leave the command running for ongoing monitoring.

| Mode | Eligibility |
| --- | --- |
| preview | Verified ZIP, matching digest, reviewer approval and successful Docker and browser replay |
| recommended | All preview checks plus the current evidence-backed recommendation |

The app runs with an isolated network, read-only filesystem and CPU, memory and process limits. A separate local gateway forwards permitted requests to the container. Each request and periodic health check rechecks the release. Keep the machine trusted and use invented data for previews.

## Inspect and stop

Use another terminal with the same interpreter, database path and deployment ID.

~~~powershell
& $python -m buildstencil.deployments status --db $db --id $deployment
& $python -m buildstencil.deployments history --db $db --id $deployment --after 0
& $python -m buildstencil.deployments stop --db $db --id $deployment
~~~

History is ordered by sequence number in pages of 200. It includes health checks, latency through the isolated gateway, release digests, failure reasons and the latest observed aggregate for the served artifact. Missing human evidence stays unknown. Timing includes Docker proxy startup. No page views, response bodies or participant identifiers are logged by the gateway.

A failed health check, suspended release or change of recommendation stops the affected deployment. Pass `--fallback VERSION` at launch to attempt one replacement. The fallback repeats the same checks and must independently qualify for the requested mode. Recommended mode cannot restore a version without a valid recommendation. If the replacement fails, serving stops. Inspect history before starting again. A forced host exit can leave a stale status or orphaned container. Check the actual listener and Docker state before assuming a service is running.

## Runtime preparation

Python uses the existing Python 3.12 slim image. Node.js uses a pinned Node 22 image and CommonJS. Flask uses Python 3.12 with Flask 3.1.2 and hash-locked wheels for Linux x86-64. Only the explicit preparation step fetches these dependencies. The application build has no network access. Use the trusted companion JSON and ZIP together for a fresh replay.

~~~powershell
& $python -m buildstencil.replay $zip --evidence $evidence
~~~

See the [field study](../fieldkit/README.md) for supervised observation collection and the [operating guide](operating-guide.md) for signed evidence and corrections. Health checks cannot measure adoption or benefit.

