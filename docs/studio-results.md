# Discovery and studio validation

Local runs on 15–16 December 2026 used synthetic problems and live Codex sessions. The integrated suite passed **279 tests and 23 subtests** with Docker and Chrome checks enabled. No participants were enrolled or public services deployed.

## Twenty unfamiliar problems

An independent agent wrote [20 cases and scoring criteria](../tests/qa/discovery_cases.json) before seeing the implementation. Each mission received only the problem. There were five cases each for investigation, manual procedure, web tool and unsupported request. The original adaptive router matched 14 of 20 expected choices. Discovery matched 20 of 20. For example, it identified the need to investigate missing theatre admissions even though the problem mentioned an existing app.

The [qualitative review](../tests/qa/discovery_review.json) of the [original plans](examples/discovery-results.json) gave 14 passes and six partial results. The six gaps involved offline restarts, whitespace, case normalization, custody records, an exact conversion and permission to send messages. Follow-up reviews produced [28 concrete checks](examples/discovery-audits.json). Two audits needed a retry after validation failed. The follow-ups used the original plans and did not receive the rubric. They have no independent rescore. Retain the original 14/20 quality result.

Separately, a live source check returned three GitHub repository descriptions, three Crossref records and a Python documentation excerpt. The example builds below used supplied synthetic notes. No external research was used to establish user benefit.

## Workshop check-in

Two teams built [a receipt view](../artifacts/adaptive/aae1b49e6ca1/A-2-390.png) and [a seat map](../artifacts/adaptive/aae1b49e6ca1/B-2-1280.png). The [mission](../artifacts/adaptive/aae1b49e6ca1/report.json) used 11 of 24 calls. Both Flask apps passed six HTTP checks, browser verification, source review and replay. Each had a separate admission engineer and interface specialist.

In a fresh container per version, four concurrent arrivals competed for one seat. Each version admitted exactly one. Four spelling variants of the same code produced one registration and three duplicate responses. Both rejected five invalid codes, preserved waiting order and displayed receipts at 390 and 1,280 pixels. See [A evidence](../artifacts/adaptive/aae1b49e6ca1/A-2-race.json) and [B evidence](../artifacts/adaptive/aae1b49e6ca1/B-2-race.json). This was one race per build. Which interface helps volunteers remains unknown.

## Existing inventory API

The [mission](../artifacts/adaptive/bbd417d1b0a3/report.json) used eight of 15 calls. Stencil received a two-file snapshot, created eight checks and assigned aggregation and HTTP compatibility work. It added case-insensitive totals while retaining the version endpoint. The [additional test run](../artifacts/adaptive/bbd417d1b0a3/A-2-challenge.json) passed 40 generated batches, ten invalid inputs and one compatibility check. This API has no browser UI.

## Replay without new model calls

Use the prepared Python and Flask runtimes from [the guide](studio.md). These commands assume the exported folders are present. The QA scripts regenerate the local result files and screenshots.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
$desk = 'artifacts/adaptive/aae1b49e6ca1'
$stock = 'artifacts/adaptive/bbd417d1b0a3'
& $python -m buildstencil.replay "$desk/A-2.zip" --evidence "$desk/A-2.json"
& $python -m buildstencil.replay "$desk/B-2.zip" --evidence "$desk/B-2.json"
& $python -m buildstencil.replay "$stock/A-2.zip" --evidence "$stock/A-2.json"
& $python -m tests.qa.queue_desk $desk A-2 B-2
& $python -m tests.qa.stock_api "$stock/A-2.zip"
~~~

Fault injection used controlled worker and verifier doubles with real Git. It exercised worker interruption, two repairs, reviewer interruption and repeated drafts. Neither live build required these repairs. Machine loss and a week of unattended operation remain untested on this version.
